"""Fetch the official archive once. Execute only verified code in a fresh job directory."""

from io import BytesIO
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic
from typing import BinaryIO

from lecturepilot.core.downloads import DownloadError, pinned_bytes
from lecturepilot.core.local_workspace import workspace_root
from lecturepilot.sources.latex_compilation_client import (
    LatexCompilationError,
    MAX_COMPILED_PDF_BYTES,
)

VERSION = "0.16.9"
DIGESTS = {
    "aarch64-apple-darwin": "edb67c61aba768289f6da441c9e6f523cfaff4f8b2a5708523ef29c543f8e88e",
    "x86_64-apple-darwin": "79d8839fa3594bfea9b2bf2ac0a0455bcc4d0de956a5e5c403107e9a72f79e86",
    "aarch64-unknown-linux-musl": "f9aa39017dbd51f111fdb93dda222178cbe51c8193508fc567b523cc74fff9c1",
    "x86_64-unknown-linux-musl": "60b13a0826ae7ad9ce34b4a2df06bff2cfcfa6dda8a915477c0cbb84e1a4a902",
}
WALL_SECONDS = 180


def prepare_binary(cache: Path, job: Path) -> None:
    arch = platform.machine().replace("arm64", "aarch64")
    system = {"Darwin": "apple-darwin", "Linux": "unknown-linux-musl"}.get(platform.system())
    target = f"{arch}-{system}"
    if target not in DIGESTS:
        raise LatexCompilationError(
            "Unsupported Tectonic platform. Configure the compiler service."
        )
    name = f"tectonic-{VERSION}-{target}.tar.gz"
    url = f"https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40{VERSION}/{name}"
    data = pinned_bytes(cache / name, url, DIGESTS[target])
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        entry = archive.getmember("tectonic")
        if not entry.isfile():
            raise LatexCompilationError("Expected the Tectonic executable in the pinned archive.")
        binary = job / "tectonic"
        with archive.extractfile(entry) as source, binary.open("xb") as output:
            shutil.copyfileobj(source, output)
        binary.chmod(0o700)


def compile_local(archive: BinaryIO, main_path: str) -> bytes:
    cache = workspace_root() / "cache" / "tectonic"
    try:
        with TemporaryDirectory(prefix="lecturepilot-tex-") as directory:
            job = Path(directory).resolve()
            prepare_binary(cache, job)
            with (job / "source.zip").open("xb") as handle:
                shutil.copyfileobj(archive, handle)
            _run(job, cache, main_path)
            (pdf,) = (job / "output").glob("*.pdf")
            if pdf.is_symlink() or not pdf.is_file() or pdf.stat().st_size > MAX_COMPILED_PDF_BYTES:
                raise LatexCompilationError("Invalid local TeX output.")
            return pdf.read_bytes()
    except DownloadError as exc:
        raise LatexCompilationError(str(exc), code="compiler_unavailable") from exc
    except (OSError, ValueError, tarfile.TarError, KeyError, subprocess.SubprocessError) as exc:
        raise LatexCompilationError("Local TeX compilation could not produce a PDF.") from exc


def _run(job: Path, cache: Path, main_path: str) -> None:
    worker = Path("apps/latex-compiler/src/local_compile.py").resolve(strict=True)
    env = {
        "HOME": str(job),
        "TMPDIR": str(job),
        "PATH": "/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "TECTONIC_CACHE_DIR": str(cache),
    }
    process = subprocess.Popen(
        [sys.executable, "-I", "-B", str(worker), main_path],
        cwd=job,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        deadline = monotonic() + WALL_SECONDS
        while process.poll() is None:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise LatexCompilationError(
                    "Local TeX compilation timed out.", code="compile_timeout"
                )
            try:
                process.wait(
                    timeout=min(0.25, remaining) if sys.platform == "darwin" else remaining
                )
            except subprocess.TimeoutExpired:
                if sys.platform == "darwin":
                    _check_mac_memory(process)
    finally:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
    if process.returncode:
        raise LatexCompilationError(
            "Local TeX compilation failed. Check source dependencies and internet access "
            "for the initial TeX bundle, or upload a PDF."
        )


def _check_mac_memory(process: subprocess.Popen) -> None:
    # Darwin does not enforce RLIMIT_AS. The worker execs Tectonic in the same PID.
    sample = subprocess.run(
        ["/bin/ps", "-o", "rss=", "-p", str(process.pid)],
        capture_output=True,
        timeout=2,
        env={},
    )
    if process.poll() is None and (sample.returncode or int(sample.stdout) > 768 * 1024):
        raise LatexCompilationError("Local TeX compilation exceeded the memory limit.")
