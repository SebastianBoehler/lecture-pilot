import os
from pathlib import Path
from tempfile import TemporaryFile

import httpx

from lecturepilot.core.durable_files import atomic_write_text, ensure_durable_directory
from lecturepilot.llm.providers import ProviderConfigurationError, ProviderRegistry


def workspace_root() -> Path:
    return Path(os.getenv("LECTUREPILOT_WORKSPACE_ROOT") or ".lecturepilot").expanduser().absolute()


def initialize_workspace(root: Path) -> None:
    ensure_durable_directory(root)
    marker = root / ".standalone"
    if marker.is_file() and not marker.is_symlink() and marker.read_text() == "LecturePilot\n":
        return
    if any(root.iterdir()):
        raise RuntimeError(
            f"Unrecognized or legacy LecturePilot data in {root}. "
            "Choose an empty workspace with LECTUREPILOT_WORKSPACE_ROOT. No files were migrated."
        )
    atomic_write_text(marker, "LecturePilot\n")


def readiness(root: Path) -> dict[str, bool]:
    checks = {}
    try:
        with TemporaryFile(dir=root) as handle:
            handle.write(b"ok")
            handle.flush()
        checks["workspace"] = True
    except OSError:
        checks["workspace"] = False
    try:
        ProviderRegistry.from_env().require_ready([])
        checks["provider"] = True
    except ProviderConfigurationError:
        checks["provider"] = False
    for service in ("latex_compiler", "document_converter"):
        url = os.getenv(f"LECTUREPILOT_{service.upper()}_URL", "").strip()
        if url:
            try:
                checks[service] = httpx.get(
                    url.rstrip("/") + "/health", timeout=2, trust_env=False
                ).is_success
            except (httpx.HTTPError, httpx.InvalidURL):
                checks[service] = False
    return checks
