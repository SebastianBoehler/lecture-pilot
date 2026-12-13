"""One prompt representation for vision-capable native providers."""

from base64 import b64decode
from typing import Literal

from pydantic_ai.messages import BinaryContent, CachePoint

from lecturepilot.llm.model_client import ModelExecutionError

ImageType = Literal["image/png", "image/jpeg", "image/webp"]


def page_image(data: bytes, media_type: ImageType = "image/png") -> BinaryContent:
    """Attach a rendered page, photograph or handwritten answer after access checks."""
    if not data or media_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise ModelExecutionError("Expected a nonempty PNG, JPEG or WebP image.")
    return BinaryContent(data=data, media_type=media_type)


def _part(part) -> str | BinaryContent:
    if isinstance(part, (str, BinaryContent)):
        return part
    if isinstance(part, dict):
        if part.get("type") == "text" and isinstance(part.get("text"), str):
            return part["text"]
        if part.get("type") == "image_url":
            url = part["image_url"]["url"]
            header, separator, payload = url.partition(";base64,")
            if separator and header.startswith("data:"):
                try:
                    return page_image(b64decode(payload, validate=True), header[5:])
                except ValueError as exc:
                    raise ModelExecutionError("Invalid base64 image.") from exc
    raise ModelExecutionError("Expected text or inline image data.")


def native_prompt(messages, provider: str) -> list[str | BinaryContent | CachePoint]:
    parts = []
    for message in messages:
        if message["role"] == "system":
            continue
        content = message["content"]
        parts.extend(_part(part) for part in (content if isinstance(content, list) else [content]))
        if message.get("cache_boundary") and provider in {"anthropic", "openrouter"}:
            parts.append(CachePoint(ttl="1h" if provider == "anthropic" else "5m"))
    return parts
