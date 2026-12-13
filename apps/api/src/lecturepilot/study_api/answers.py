"""Answer payloads: validation against the issued item, image checks, content-addressed storage.

Images are untrusted: only structurally plausible PNG and JPEG files (signature, bounded
header, end marker), bounded in size and count, stored once under their SHA-256 through an
exclusive, flushed temporary file and never decoded here. The answer digest covers every
field and the image digests, so an identical retry is recognised and a changed payload is a
conflict. A committed answer is read back only when it matches the digest in its commit
event: a missing or changed file fails loudly (500 `answer_damaged`) and is never graded.
"""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict

from lecturepilot.study.items import Item
from lecturepilot.study.learner_state import AttemptRecord
from lecturepilot.study_api.item_wire import canonical_steps, has_steps
from lecturepilot.study_api.paths import StudyPaths, require_image_name
from lecturepilot.study_api.safe_files import LinkedPath, read_bytes, write_blob

MAX_IMAGES = 8
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_TEXT = 100_000
MAX_PIXELS_SIDE = 20_000
_PNG = b"\x89PNG\r\n\x1a\n"
_PNG_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"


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


def _image_kind(data: bytes) -> str | None:
    if data.startswith(_PNG) and data[8:16] == b"\x00\x00\x00\rIHDR":
        width, height = struct.unpack(">II", data[16:24])
        sides_ok = 0 < width <= MAX_PIXELS_SIDE and 0 < height <= MAX_PIXELS_SIDE
        return "png" if sides_ok and data.endswith(_PNG_END) else None
    if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9") and len(data) > 6:
        return "jpg"
    return None


def image_upload(data: bytes) -> Upload:
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Each image must be at most 10 MB.")
    ext = _image_kind(data)
    if ext is None:
        raise HTTPException(415, "Images must be complete PNG or JPEG files.")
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


def check_draft(draft: StoredAnswer, item: Item, attempt_id: str, variant: str) -> None:
    """An autosaved draft may be incomplete, but the fields it supplies must fit (422)."""
    if draft.choice is not None and draft.choice not in _choices(item, variant):
        raise HTTPException(422, "Unknown choice for this item.")
    if draft.ordering is not None:
        steps = set(canonical_steps(item, attempt_id)) if has_steps(item) else set()
        if not steps or len(set(draft.ordering)) != len(draft.ordering):
            raise HTTPException(422, "ordering must name this item's steps once each.")
        if not set(draft.ordering) <= steps:
            raise HTTPException(422, "ordering must name this item's steps once each.")


def committable(draft: StoredAnswer, item: Item, attempt_id: str, variant: str) -> StoredAnswer:
    """What of a draft is committed at the end of a mock: an incomplete ordering is dropped,
    and a draft with nothing left counts as could-not-start."""
    if draft.could_not_start:
        return StoredAnswer(could_not_start=True)
    steps = canonical_steps(item, attempt_id) if has_steps(item) else []
    complete = draft.ordering is not None and sorted(draft.ordering) == sorted(steps)
    choice = draft.choice if draft.choice in _choices(item, variant) else None
    kept = draft.model_copy(update={"ordering": draft.ordering if complete else None})
    kept = kept.model_copy(update={"choice": choice})
    return kept if not kept.empty() else StoredAnswer(could_not_start=True)


def _choices(item: Item, variant: str) -> set[str]:
    if item.form != "mcq" or variant == "without_choices":
        return set()
    return {c.id for c in item.choices}


def store_images(directory: Path, uploads: list[Upload], root: Path) -> list[str]:
    for upload in uploads:
        write_blob(directory / upload.name, upload.data, root)
    return [u.name for u in uploads]


def image_bytes(directory: Path, name: str, root: Path) -> tuple[bytes, str]:
    try:
        data = read_bytes(directory / require_image_name(name), root)
    except LinkedPath:
        data = None
    if data is None:
        raise HTTPException(404, "Image not found.")
    media = "image/png" if name.endswith(".png") else "image/jpeg"
    return data, media


class DamagedAnswer(HTTPException):
    def __init__(self, attempt_id: str) -> None:
        super().__init__(
            500,
            {
                "code": "answer_damaged",
                "attempt_id": attempt_id,
                "message": "The saved answer of this attempt is missing or does not match "
                "what was committed. It is not shown or graded.",
            },
        )


def load_answer(paths: StudyPaths, record: AttemptRecord, *, paper: bool = False) -> StoredAnswer:
    """The committed answer, checked against the digest its commit event recorded."""
    attempt_id = record.attempt_id
    try:
        raw = read_bytes(paths.answer_dir(attempt_id) / "answer.json", paths.root)
        answer = StoredAnswer.model_validate_json(raw) if raw is not None else None
    except (LinkedPath, ValueError):
        answer = None
    if answer is None or (record.answer_sha256 and answer.digest() != record.answer_sha256):
        raise DamagedAnswer(attempt_id)
    if answer.empty() and not answer.could_not_start and not (record.paper or paper):
        raise DamagedAnswer(attempt_id)
    return answer
