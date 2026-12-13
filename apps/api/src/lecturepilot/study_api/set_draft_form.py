"""The multipart form of an autosaved set answer (`PUT .../answers/{item_id}`), shared by
browser mocks and browser worksheets."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Annotated

from fastapi import File, Form, HTTPException, UploadFile

from lecturepilot.study_api.answers import (
    StoredAnswer,
    Upload,
    build_answer,
    parse_flag,
    read_uploads,
)


@dataclass(frozen=True)
class DraftForm:
    draft: StoredAnswer
    keep: list[str]  # image URLs of earlier saves that stay attached
    uploads: list[Upload]
    key: str | None  # idempotency key of this save


def draft_form(
    markdown: Annotated[str, Form()] = "",
    could_not_start: Annotated[str, Form()] = "false",
    choice: Annotated[str | None, Form()] = None,
    numeric: Annotated[str | None, Form()] = None,
    ordering: Annotated[str | None, Form()] = None,
    keep_images: Annotated[str, Form()] = "[]",
    idempotency_key: Annotated[str | None, Form(max_length=200)] = None,
    images: Annotated[list[UploadFile], File(alias="images[]")] = [],
) -> DraftForm:
    try:
        keep = json.loads(keep_images)
    except ValueError as error:
        raise HTTPException(422, "keep_images must be a JSON array of image URLs.") from error
    if not isinstance(keep, list) or not all(isinstance(k, str) for k in keep):
        raise HTTPException(422, "keep_images must be a JSON array of image URLs.")
    draft = build_answer(
        markdown=markdown,
        choice=choice,
        numeric=numeric,
        ordering=ordering,
        image_names=[],
        could_not_start=parse_flag(could_not_start),
    )
    return DraftForm(draft, keep, read_uploads(images), idempotency_key)
