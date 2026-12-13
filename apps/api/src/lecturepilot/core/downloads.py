"""Small pinned assets. Verify both cached files and new downloads before use."""

from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

from lecturepilot.core.durable_files import exclusive_file_lock

MAX_BYTES = 64 * 1024 * 1024


class DownloadError(RuntimeError):
    pass


def pinned_bytes(path: Path, url: str, digest: str) -> bytes:
    with exclusive_file_lock(path):
        if path.is_file():
            data = path.read_bytes()
            _verify(data, digest, path.name)
            return data
        data = download_verified(path.name, url, digest)
        with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            try:
                handle.write(data)
                handle.flush()
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        return data


def download_verified(name: str, url: str, digest: str) -> bytes:
    try:
        with httpx.stream(
            "GET", url, follow_redirects=True, timeout=90, trust_env=False
        ) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes():
                if len(data) + len(chunk) > MAX_BYTES:
                    raise DownloadError(f"{name} exceeds the download limit.")
                data.extend(chunk)
    except httpx.HTTPError as error:
        raise DownloadError(f"Cannot download {name}. Check internet access.") from error
    _verify(data, digest, name)
    return bytes(data)


def _verify(data: bytes, digest: str, name: str) -> None:
    if sha256(data).hexdigest() != digest:
        raise DownloadError(f"{name} checksum mismatch. Remove any corrupted cache file.")
