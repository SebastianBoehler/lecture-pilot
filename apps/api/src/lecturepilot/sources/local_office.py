"""Decode only a verified OOXML snapshot with the selected MarkItDown converter."""

from hashlib import sha256 as digest
from io import BytesIO
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lecturepilot.core.durable_files import exclusive_file_lock
from lecturepilot.sources.course_material_formats import COURSE_MATERIAL_FORMATS
from lecturepilot.sources.document_converter_client import DocumentConverterError, MAX_ARCHIVE_BYTES
from lecturepilot.sources.source_normalization_models import (
    NormalizedBlock,
    NormalizedDocument,
    SourceLocator,
)
from lecturepilot.sources.source_normalization_store import load_normalized_document


class LocalOfficeConverter:
    def convert(
        self, *, path: Path, source_path: str, sha256: str, normalized_root: Path
    ) -> NormalizedDocument:
        if not re.fullmatch("[a-f0-9]{64}", sha256):
            raise DocumentConverterError("Invalid source revision.")
        target = normalized_root / sha256
        try:
            with exclusive_file_lock(target):
                if target.exists():
                    return load_normalized_document(normalized_root, sha256)
                suffix = path.suffix.lower()
                spec = COURSE_MATERIAL_FORMATS[suffix]
                if path.is_symlink() or path.stat().st_size > spec.max_bytes:
                    raise DocumentConverterError("Invalid Office file.")
                data = path.read_bytes()
                if digest(data).hexdigest() != sha256:
                    raise DocumentConverterError("Office file changed during conversion.")
                with ZipFile(BytesIO(data)) as archive:
                    entries = archive.infolist()
                    if (
                        len(entries) > 10_000
                        or sum(i.file_size for i in entries) > MAX_ARCHIVE_BYTES
                    ):
                        raise DocumentConverterError("Expanded Office file exceeds the size limit.")
                markdown = _convert(data, suffix)
                with TemporaryDirectory(dir=normalized_root) as temporary:
                    staging = Path(temporary).resolve()
                    output = staging / "revision"
                    output.mkdir()
                    warnings = []
                    if suffix == ".pptx":
                        if executable := shutil.which("soffice"):
                            _render(executable, data, staging, output)
                        else:
                            warnings.append(
                                "Slide text only. Export the slides as PDF for visuals."
                            )
                    document = NormalizedDocument(
                        schema_version=1,
                        source_path=source_path,
                        source_sha256=sha256,
                        media_type=next(iter(spec.media_types)),
                        blocks=list(_blocks(markdown, suffix)),
                        warnings=warnings,
                    )
                    if not document.blocks and not (output / "rendered.pdf").exists():
                        raise DocumentConverterError(
                            "No readable Office content. Export as PDF for vision."
                        )
                    (output / "content.md").write_text(markdown, encoding="utf-8")
                    (output / "manifest.json").write_text(
                        document.model_dump_json(), encoding="utf-8"
                    )
                    output.rename(target)
                    return document
        except DocumentConverterError:
            raise
        except Exception as error:
            raise DocumentConverterError(
                f"Could not convert Office document {source_path}."
            ) from error


def _convert(data: bytes, suffix: str) -> str:
    from markitdown import StreamInfo
    from markitdown.converters import DocxConverter, PptxConverter, XlsxConverter

    converter = {".docx": DocxConverter, ".pptx": PptxConverter, ".xlsx": XlsxConverter}[suffix]()
    return converter.convert(BytesIO(data), StreamInfo(extension=suffix)).markdown


def _blocks(markdown: str, suffix: str):
    marker = {".pptx": r"^<!-- Slide number: (\d+) -->$", ".xlsx": r"^## (.+)$"}.get(suffix)
    parts = re.split(marker, markdown, flags=re.MULTILINE) if marker else [markdown]
    for index in range(0, len(parts), 2):
        locator = SourceLocator()
        if index:
            label = parts[index - 1]
            locator = (
                SourceLocator(slide=int(label)) if suffix == ".pptx" else SourceLocator(sheet=label)
            )
        text = parts[index].strip()
        for start in range(0, len(text), 60_000):
            yield NormalizedBlock(
                kind="table" if suffix == ".xlsx" else "paragraph",
                text=text[start : start + 60_000],
                locator=locator,
                extraction="native",
            )


def _render(executable: str, data: bytes, staging: Path, output: Path) -> None:
    source = staging / "rendered.pptx"
    source.write_bytes(data)
    command = [
        executable,
        "--headless",
        "--safe-mode",
        "--nologo",
        "--nodefault",
        "--norestore",
        f"-env:UserInstallation={(staging / 'profile').as_uri()}",
        "--convert-to",
        "pdf",
        "--outdir",
        str(output),
        str(source),
    ]
    try:
        subprocess.run(
            command,
            cwd=staging,
            check=True,
            timeout=45,
            env={"HOME": str(staging), "PATH": "/usr/bin:/bin", "TMPDIR": str(staging)},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with (output / "rendered.pdf").open("rb") as pdf:
            if pdf.read(5) != b"%PDF-":
                raise DocumentConverterError("LibreOffice did not produce a PDF.")
    except (OSError, subprocess.SubprocessError) as error:
        raise DocumentConverterError(
            "Slide rendering failed. Check LibreOffice or export as PDF."
        ) from error
