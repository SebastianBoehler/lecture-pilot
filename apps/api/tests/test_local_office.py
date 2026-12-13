from hashlib import sha256
from pathlib import Path
import shutil
from zipfile import ZipFile

from openpyxl import Workbook
from pptx import Presentation
import pytest

from lecturepilot.sources.document_converter_client import DocumentConverterError
from lecturepilot.sources.source_bundle import SourceBundleFile
from lecturepilot.sources.source_document_normalization import normalize_selected_documents
from lecturepilot.sources.source_normalization_store import load_normalized_document


def normalize(path: Path, kind: str):
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    root = path.parent / "normalized"
    normalize_selected_documents(
        files=[SourceBundleFile(path.name, kind, len(data), digest)],
        source_root=path.parent,
        normalized_root=root,
    )
    return root / digest, load_normalized_document(root, digest)


def test_docx_native_markdown(tmp_path):
    path = tmp_path / "notes.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
        <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>""",
        )
        archive.writestr(
            "word/document.xml",
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
        <w:body><w:p><w:r><w:t>Bayes theorem</w:t></w:r></w:p></w:body></w:document>""",
        )
    folder, document = normalize(path, "document")
    assert "Bayes theorem" in (folder / "content.md").read_text()
    assert document.blocks[0].text == "Bayes theorem"
    assert normalize(path, "document")[1] == document


def test_spreadsheet_preserves_sheet_name(tmp_path):
    book = Workbook()
    book.active.title = "Scores"
    book.active.append(["Class", "Result"])
    book.active.append(["Math", 92])
    path = tmp_path / "grades.xlsx"
    book.save(path)
    _, document = normalize(path, "spreadsheet")
    assert document.blocks[0].locator.sheet == "Scores"
    assert "92" in document.blocks[0].text


def slides(tmp_path):
    deck = Presentation()
    for title in ["Prior", "Posterior"]:
        deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = title
    path = tmp_path / "lecture.pptx"
    deck.save(path)
    return path


def test_slide_text_and_warning_without_soffice(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    folder, document = normalize(slides(tmp_path), "presentation")
    assert not (folder / "rendered.pdf").exists()
    assert "PDF" in document.warnings[0]
    assert [b.locator.slide for b in document.blocks] == [1, 2]
    assert "Posterior" in document.blocks[1].text


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is optional")
def test_local_slide_render(tmp_path):
    folder, document = normalize(slides(tmp_path), "presentation")
    assert (folder / "rendered.pdf").read_bytes().startswith(b"%PDF-")
    assert not document.warnings


def test_rejects_invalid_office_data(tmp_path):
    path = tmp_path / "notes.docx"
    path.write_text("invalid")
    with pytest.raises(DocumentConverterError):
        normalize(path, "document")
    assert not list(tmp_path.rglob("manifest.json"))
