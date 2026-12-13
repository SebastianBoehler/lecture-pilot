"""Content of the help ladder: prompt → cue → sibling worked example → worked step.

Prompt and cue are written once per item revision by one structured call and cached at
course level; they are checked so that no reference line, numeric answer or MCQ key text
leaks. A sibling worked example prefers an authentic item of the same family whose solution
is already exposed, and never uses a family's last fresh item when another sibling exists.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study.items import Item
from lecturepilot.study_api.attempt_views import CourseData
from lecturepilot.study_api.model_seam import StudyCall

MIN_LINE = 24


class HintOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str
    cue: str


HINT_INSTRUCTIONS = """You write two graded hints for one exam task, in the task's language.
- prompt: one short question that makes the learner recall what is asked and which kind of
  idea applies, without naming the method or any intermediate result.
- cue: names the relevant principle or the first move in one or two sentences, but does not
  carry it out and gives no intermediate or final result.
- Never copy any part of the reference solution. Markdown with $...$ math is allowed."""


def private_lines(item: Item) -> set[str]:
    texts = [item.private.reference or "", item.private.worked_solution or ""]
    return {
        line
        for text in texts
        for raw in text.splitlines()
        if len(line := " ".join(raw.split())) >= MIN_LINE
    }


def leaks(text: str, item: Item) -> bool:
    flat = " ".join(text.split())
    if any(line in flat for line in private_lines(item)):
        return True
    answer = item.private.numeric_answer
    if answer is not None and re.search(rf"(?<![\d.]){re.escape(f'{answer:g}')}(?![\d.])", flat):
        return True
    if item.form == "mcq":
        key = next((c.text for c in item.choices if c.id == item.private.mcq_key), "")
        return len(key) >= 12 and key in flat
    return False


def hint_call(item: Item) -> StudyCall:
    def check(output: dict) -> dict:
        parsed = HintOut.model_validate(output)
        for name in ("prompt", "cue"):
            text = getattr(parsed, name).strip()
            if not text or len(text) > 1_200:
                raise ValueError(f"{name} must be a short non-empty hint")
            if leaks(text, item):
                raise ValueError(f"{name} reveals part of the solution; rewrite it")
        return parsed.model_dump()

    task = "\n".join([item.stem, *(f"({s.label}) {s.stem}" for s in item.subparts)])
    reference = item.private.reference or item.private.worked_solution or "(none)"
    return StudyCall(
        stage="study.hint",
        instructions=HINT_INSTRUCTIONS,
        context=f"Task:\n{task}\n\nReference (private, never copy):\n{reference}",
        prompt="Write the prompt and the cue.",
        schema=provider_json_schema(HintOut),
        validate=check,
        max_tokens=1_500,
        tier="utility",
    )


def solution_text(item: Item) -> str | None:
    return item.private.worked_solution or item.private.reference


def first_step(item: Item) -> str | None:
    text = solution_text(item)
    if not text:
        return None
    chunks = [c.strip() for c in re.split(r"\n\s*\n", text) if c.strip()]
    if len(chunks) < 2:
        lines = [line for line in text.splitlines() if line.strip()]
        chunks = lines if len(lines) >= 2 else [text.strip()]
    if len(chunks) == 1:
        sentences = re.split(r"(?<=[.!?])\s+", chunks[0])
        return " ".join(sentences[: max(1, len(sentences) // 3)])
    return chunks[0]


def worked_example_markdown(item: Item, heading: str) -> str:
    task = "\n\n".join([item.stem, *(f"**({s.label})** {s.stem}" for s in item.subparts)])
    return f"**{heading}**\n\n{task}\n\n**Solution**\n\n{solution_text(item)}"


def choose_sibling(data: CourseData, item: Item) -> Item | None:
    open_items = {a.item_id for a in data.state.open_attempts()}
    seen = set(data.state.exposed_items) | {a.item_id for a in data.state.committed()}
    candidates = [
        other
        for other in data.snapshot.items
        if other.id != item.id
        and other.status == "active"
        and other.id not in open_items
        and solution_text(other)
        and (other.family_id == item.family_id or set(other.concept_ids) & set(item.concept_ids))
        and not data.state.is_flagged(other.id, other.revision)
    ]

    def fresh_in_family(other: Item) -> int:
        return sum(
            1
            for i in data.snapshot.items
            if i.family_id == other.family_id and i.status == "active" and i.id not in seen
        )

    def rank(other: Item) -> tuple:
        last_fresh = other.id not in seen and fresh_in_family(other) <= 1
        return (
            other.family_id != item.family_id,
            not other.authentic,
            other.id not in seen,
            last_fresh,
            other.id,
        )

    return min(candidates, key=rank) if candidates else None
