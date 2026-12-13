import os
from pathlib import Path

import httpx

from lecturepilot.core.durable_files import (
    atomic_write_text,
    ensure_durable_directory,
    exclusive_file_lock,
)
from lecturepilot.llm.providers import ProviderConfigurationError, ProviderRegistry


def workspace_root() -> Path:
    return Path(os.getenv("LECTUREPILOT_WORKSPACE_ROOT") or ".lecturepilot").expanduser().absolute()


def _has_data(root: Path, directory: Path) -> bool:
    for path in directory.iterdir():
        if path.is_symlink():
            return True
        if path.is_dir():
            if _has_data(root, path):
                return True
        elif not path.is_file() or not (
            path.name.casefold() in {".ds_store", "thumbs.db"}
            or (directory == root and path.name in {"model-usage.jsonl", ".model-usage.jsonl.lock"})
        ):
            return True
    return False


def initialize_workspace(root: Path) -> None:
    ensure_durable_directory(root)
    _initialize_marker(root)
    # A restored log may have no companion lock. Create it before /usage can be read.
    log = root / "model-usage.jsonl"
    if log.is_file():
        with exclusive_file_lock(log):
            pass


def _initialize_marker(root: Path) -> None:
    marker = root / ".standalone"
    if marker.is_file() and not marker.is_symlink() and marker.read_text() == "LecturePilot\n":
        return
    if _has_data(root, root):
        raise RuntimeError(
            f"Unrecognized or legacy LecturePilot data in {root}. "
            "Choose an empty workspace with LECTUREPILOT_WORKSPACE_ROOT. No files were migrated."
        )
    atomic_write_text(marker, "LecturePilot\n")


def readiness(root: Path) -> dict[str, bool]:
    checks = {"workspace": root.is_dir() and os.access(root, os.W_OK | os.X_OK)}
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
