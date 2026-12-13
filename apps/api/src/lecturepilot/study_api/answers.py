"""Answer payloads: validation against the issued item, image checks, content-addressed storage.

Images are untrusted: only PNG and JPEG by magic bytes, bounded in size and count, stored
once under their SHA-256 and never decoded here. The answer digest covers every field and
the image digests, so an identical retry is recognised and a changed payload is a conflict.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict

from lecturepilot.core.durable_files import ensure_durable_directory
from lecturepilot.study.items import Item
from lecturepilot.study_api.item_wire import canonical_steps, has_steps
from lecturepilot.study_api.paths import require_image_name

MAX_IMAGES = 8
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_TEXT = 100_000


class StoredAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    markdown: str = ""
    choice: str | None = None
    numeric: str | None = None
    ordering: list[str] | None = None
    images: list[str] = []  # stored names: <sha256>.png|jpg
    could_not_start: bool = False

    def digest(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def empty(self) -> bool:
        return not (
            self.markdown.strip() or self.choice or self.numeric or self.ordering or self.images
        )


@dataclass(frozen=True)
class Upload:
    name: str  # <sha256>.<ext>
    data: bytes


def image_upload(data: bytes) -> Upload:
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Each image must be at most 10 MB.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        ext = "jpg"
    else:
        raise HTTPException(415, "Images must be PNG or JPEG.")
    return Upload(name=f"{hashlib.sha256(data).hexdigest()}.{ext}", data=data)


def read_uploads(files) -> list[Upload]:
    if len(files) > MAX_IMAGES:
        raise HTTPException(413, f"At most {MAX_IMAGES} images per answer.")
    return [image_upload(f.file.read(MAX_IMAGE_BYTES + 1)) for f in files]


def parse_flag(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if value in (None, "", "false", "0"):
        return False
    if value in ("true", "1"):
        return True
    raise HTTPException(422, "could_not_start must be true or false.")


def parse_ordering(value: str | None) -> list[str] | None:
    if not value:
        return None
    try:
        parsed = json.loads(value)
    except ValueError as error:
        raise HTTPException(422, "ordering must be a JSON array of step ids.") from error
    if not isinstance(parsed, list) or not all(isinstance(v, str) for v in parsed):
        raise HTTPException(422, "ordering must be a JSON array of step ids.")
    return parsed


def build_answer(
    *,
    markdown: str,
    choice: str | None,
    numeric: str | None,
    ordering: str | list[str] | None,
    image_names: list[str],
    could_not_start: bool,
) -> StoredAnswer:
    if len(markdown) > MAX_TEXT:
        raise HTTPException(413, "The answer text is too long.")
    steps = parse_ordering(ordering) if isinstance(ordering, str) else ordering
    return StoredAnswer(
        markdown=markdown,
        choice=choice or None,
        numeric=(numeric or "").strip() or None,
        ordering=steps or None,
        images=[require_image_name(n) for n in image_names],
        could_not_start=could_not_start,
    )


def check_answer(answer: StoredAnswer, item: Item, attempt_id: str, variant: str) -> None:
    """Refuse payloads that do not fit the issued item (422)."""
    if answer.could_not_start:
        if not answer.empty():
            raise HTTPException(422, "A 'could not start' answer carries no other fields.")
        return
    if answer.empty():
        raise HTTPException(422, "The answer is empty; use could_not_start instead.")
    choices = {c.id for c in item.choices}
    if answer.choice is not None:
        if item.form != "mcq" or variant == "without_choices" or answer.choice not in choices:
            raise HTTPException(422, "Unknown choice for this item.")
    elif item.form == "mcq" and variant != "without_choices":
        raise HTTPException(422, "Choose one option.")
    if answer.ordering is None and has_steps(item):
        raise HTTPException(422, "Put the steps in order, or keep the shown order explicitly.")
    if answer.ordering is not None:
        if not has_steps(item):
            raise HTTPException(422, "This item has no steps to order.")
        if sorted(answer.ordering) != sorted(canonical_steps(item, attempt_id)):
            raise HTTPException(422, "ordering must list every step id exactly once.")


def store_images(directory: Path, uploads: list[Upload]) -> list[str]:
    ensure_durable_directory(directory)
    for upload in uploads:
        target = directory / upload.name
        if not target.exists():
            temporary = directory / f".{upload.name}.tmp"
            temporary.write_bytes(upload.data)
            temporary.chmod(0o600)
            temporary.replace(target)
    return [u.name for u in uploads]


def image_bytes(directory: Path, name: str) -> tuple[bytes, str]:
    path = directory / require_image_name(name)
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Image not found.")
    media = "image/png" if name.endswith(".png") else "image/jpeg"
    return path.read_bytes(), media
