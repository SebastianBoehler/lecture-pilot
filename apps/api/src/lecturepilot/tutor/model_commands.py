from __future__ import annotations

from lecturepilot.core.models import (
    AgentTurnInput,
    CanvasCommand,
)
from lecturepilot.llm.providers import ProviderConfigurationError


def canvas_outline_stable(turn: AgentTurnInput) -> str:
    """Document-order outline shared across turns.

    Focus never reorders or expands it, and learner-owned sections are listed separately
    after the cache boundary by ``learner_sections_outline``.
    """
    document = turn.canvas_context
    if document is None:
        return "Canvas context: unavailable. Use the current section id only."
    learner_ids = set(turn.learner_section_ids)
    lines = [
        f"Canvas title: {document.title}",
        f"Canvas source: {document.source_ref}",
        "Allowed canvas targets:",
    ]
    for section in document.sections:
        if section.id not in learner_ids:
            lines.extend(_section_lines(section, block_limit=5))
    return _trim_text("\n".join(lines), 9000)


def learner_sections_outline(turn: AgentTurnInput) -> str:
    document = turn.canvas_context
    learner_ids = set(turn.learner_section_ids)
    if document is None or not learner_ids:
        return "Learner-owned canvas sections: none."
    lines = ["Learner-owned canvas sections (also allowed canvas targets):"]
    previous = "start"
    for section in document.sections:
        if section.id in learner_ids:
            lines.append(f"- placed after section_id={previous}")
            lines.extend(_section_lines(section, block_limit=5))
        previous = section.id
    return _trim_text("\n".join(lines), 6000)


def focused_section_blocks(turn: AgentTurnInput, *, teaching_only: bool = False) -> str:
    document = turn.canvas_context
    focused_id = turn.canvas_state.focused_section_id
    if document is None or not focused_id:
        return "Focused section blocks: none."
    section = next((item for item in document.sections if item.id == focused_id), None)
    if section is None:
        return "Focused section blocks: none."
    if teaching_only:
        section = section.model_copy(
            update={
                "blocks": [
                    block
                    for block in section.blocks
                    if block.type not in {"prediction", "checkpoint", "quiz"}
                ],
            }
        )
    lines = [
        f"Focused section blocks for {section.id}:",
        *_section_lines(section, block_limit=None),
    ]
    return _trim_text("\n".join(lines), 9000)


def _section_lines(section, *, block_limit: int | None) -> list[str]:
    lines = [f"- section_id={section.id}; title={section.title}"]
    blocks = section.blocks if block_limit is None else section.blocks[:block_limit]
    for block in blocks:
        excerpt = _block_excerpt(
            block.type, block.text, block.items, block.caption, block.asset_path
        )
        if excerpt:
            lines.append(f"  span_id={block.id}; type={block.type}; text={excerpt}")
    return lines


def resolve_provider_canvas_commands(
    commands: list[CanvasCommand], turn: AgentTurnInput
) -> list[CanvasCommand]:
    focus = [command for command in commands if command.type == "focus_section"]
    highlights = [command for command in commands if command.type == "highlight_span"]
    if len(focus) != 1 or len(highlights) != 1:
        raise ProviderConfigurationError(
            "Model response requires exactly one focus and one highlight command."
        )
    allowed_sections = _allowed_section_ids(turn)
    allowed_spans = _allowed_span_ids(turn)
    if not allowed_sections or not allowed_spans:
        raise ProviderConfigurationError("Canvas navigation cannot be validated without context.")
    if focus[0].section_id not in allowed_sections:
        raise ProviderConfigurationError("Model focus target is not in the canvas context.")
    highlight = highlights[0]
    if highlight.span_id not in allowed_spans:
        raise ProviderConfigurationError("Model highlight target is not in the canvas context.")
    expected_section = _section_for_span(turn, highlight.span_id or "")
    return [
        command.model_copy(update={"section_id": expected_section})
        if command is highlight
        else command
        for command in commands
    ]


def _allowed_section_ids(turn: AgentTurnInput) -> set[str]:
    if turn.canvas_context is None:
        return set()
    return {section.id for section in turn.canvas_context.sections}


def _allowed_span_ids(turn: AgentTurnInput) -> set[str]:
    if turn.canvas_context is None:
        return set()
    return {block.id for section in turn.canvas_context.sections for block in section.blocks}


def _section_for_span(turn: AgentTurnInput, span_id: str) -> str | None:
    if turn.canvas_context is None:
        return None
    for section in turn.canvas_context.sections:
        if any(block.id == span_id for block in section.blocks):
            return section.id
    return None


def _block_excerpt(
    block_type: str, text: str | None, items: list[str], caption: str | None, asset_path: str | None
) -> str:
    if block_type == "asset":
        return _trim_text(caption or asset_path or "asset", 180)
    if items:
        return _trim_text("; ".join(items[:5]), 260)
    return _trim_text(text or "", 260)


def _trim_text(value: str, limit: int) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."
