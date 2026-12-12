"""Convert tutor-provided quiz fields into canvas Markdown."""

import json
from lecturepilot.core.storage_layout import safe_id


def quiz_block_from_lines(lines: list[str], start: int) -> tuple[list[str], int]:
    question = ""
    items: list[tuple[str, bool]] = []
    current_text = ""
    current_correct = False
    in_items = False
    index = start + 1
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        if stripped == "items:":
            in_items = True
            index += 1
            continue
        if stripped.startswith("text:") and not in_items:
            question = _unquote(stripped.partition(":")[2].strip())
        elif stripped.startswith("- "):
            if current_text:
                items.append((current_text, current_correct))
            current_text = ""
            current_correct = False
        elif stripped.startswith("text:"):
            current_text = _unquote(stripped.partition(":")[2].strip())
        elif stripped.startswith("correct:"):
            current_correct = stripped.partition(":")[2].strip().lower() == "true"
        elif stripped.endswith(":"):
            break
        index += 1
    if current_text:
        items.append((current_text, current_correct))
    block = ['<!-- block id="generated-quiz" type="quiz" -->', ":::quiz", question]
    for item, correct in items:
        block.append(f"- {'[x] ' if correct else ''}{item}")
    block.append(":::")
    return block, index


def schema_quiz_from_lines(lines: list[str]) -> list[str] | None:
    stripped_lines = [line.strip() for line in lines]
    looks_like_quiz = (
        "type=quiz" in stripped_lines
        or "--- quiz" in stripped_lines
        or (
            "items:" in stripped_lines
            and any(line.startswith("correct") for line in stripped_lines)
        )
    )
    if not looks_like_quiz:
        return None
    block_id = safe_id(line_value(lines, "span_id") or "generated-quiz")
    question = line_value(lines, "text")
    items = _schema_items_from_lines(lines)
    block = [f'<!-- block id="{block_id}" type="quiz" -->', ":::quiz", question]
    for item, correct in items:
        block.append(f"- {'[x] ' if correct else ''}{item}")
    block.append(":::")
    return block


def _schema_items_from_lines(lines: list[str]) -> list[tuple[str, bool]]:
    items: list[tuple[str, bool]] = []
    in_items = False
    current_text = ""
    current_correct = False
    for line in lines:
        stripped = line.strip()
        if stripped == "items:":
            in_items = True
            continue
        if not in_items:
            continue
        if stripped.startswith("id="):
            if current_text:
                items.append((current_text, current_correct))
            current_text = ""
            current_correct = False
        elif stripped.startswith("- id:"):
            if current_text:
                items.append((current_text, current_correct))
            current_text = ""
            current_correct = False
        elif stripped.startswith("text=") or stripped.startswith("text:"):
            current_text = _field_value(stripped)
        elif stripped.startswith("correct=") or stripped.startswith("correct:"):
            current_correct = _field_value(stripped).lower() == "true"
        elif not stripped.startswith("---") and not _is_schema_assignment(stripped):
            if current_text:
                items.append((current_text, current_correct))
            current_text = stripped
            current_correct = False
    if current_text:
        items.append((current_text, current_correct))
    return items


def line_value(lines: list[str], key: str) -> str:
    equals_prefix = f"{key}="
    colon_prefix = f"{key}:"
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(equals_prefix) or stripped.startswith(colon_prefix):
            return _field_value(stripped)
    return ""


def _is_schema_assignment(line: str) -> bool:
    key = line.partition("=")[0].partition(":")[0].strip()
    return key in {"id", "section_id", "span_id", "title", "type", "text", "correct"}


def _field_value(line: str) -> str:
    _, separator, value = line.partition("=")
    if not separator:
        _, _, value = line.partition(":")
    return _unquote(value.strip())


def _unquote(value: str) -> str:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return value.strip("\"'")
    return str(parsed)
