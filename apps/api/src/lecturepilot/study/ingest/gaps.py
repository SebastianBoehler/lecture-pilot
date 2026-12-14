"""Step 6: generated items only where a concept lacks authentic practice.

Grounded in the concept's anchored excerpts (never sealed or solution material), checked
deterministically, reviewed by one critic call, repaired at most once and never re-reviewed.
Items that still fail are hidden with content-free reasons.
"""

from __future__ import annotations

import hashlib
from typing import Literal

from lecturepilot.study.ingest.artifacts import artifact_key, language_line
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.gap_checks import GapItemsOut, check_gap_item
from lecturepilot.study.ingest.model_client import ModelRequest

GAP_PROMPT = "gaps-v3"
CRITIC_PROMPT = "gap-critic-v1"
REPAIR_PROMPT = "gap-repair-v1"

INSTRUCTIONS = """You write practice items for one course concept, grounded only in the excerpts.
- Produce exactly one item per requested slot, in order. "applied" means a problem the
  student must solve (free_response, derivation or numeric); "recall_or_explain" means a
  recall, explain or mcq item.
- Stems never reveal the answer or the method's name when that is the point being tested.
- The stem states everything a full answer must contain (e.g. "mit Rechenweg", "begründen
  Sie", "an einem Beispiel"); criteria check only what the stem asks for.
- reference: a complete model solution. criteria: idea units a grader can check, points
  summing to the item's points; check "result" only for the final answer an answer key
  decides (else "reasoning"); facet: recall, explain, apply, transfer (only for a context
  the item explicitly changes) or discriminate (which concept or method applies). mcq: 3-5 choices, exactly one correct (mcq_key), one short
  explanation per choice. numeric: numeric_answer as a plain decimal.
- excerpt_ids: the excerpts the item is grounded in. Write LaTeX between $...$."""

CRITIC = """You review generated practice items against the excerpts they cite.
Flag an item when its reference is wrong, it is ambiguous or unanswerable, not grounded in
the excerpts, the stem gives the answer away, or an mcq has zero or several correct choices."""

Category = Literal[
    "none", "wrong_reference", "ambiguous", "not_grounded", "gives_answer_away", "mcq_key", "other"
]


class VerdictOut(Output):
    index: int
    ok: bool
    category: Category
    detail: str


class CriticOut(Output):
    verdicts: list[VerdictOut]


def gap_item_id(concept_id: str, slot: int) -> str:
    return "it-g-" + hashlib.sha256(f"{concept_id}\0{slot}".encode()).hexdigest()[:16]


async def fill_gap(
    runner: StepRunner,
    concept: dict,
    excerpts: dict[str, str],
    slots: list[str],
    language: str = "en",
) -> dict:
    """Return {"items": [[slot_index, item]], "hidden": [[slot_index, reasons]], "repaired"}."""
    context = _context(concept, excerpts, language)
    ids = set(excerpts)

    def check(output: GapItemsOut) -> None:
        if len(output.items) != len(slots):
            raise ValueError(f"return exactly {len(slots)} items")

    base = ModelRequest(
        step="gaps",
        instructions=INSTRUCTIONS,
        context=context,
        prompt="Slots: " + ", ".join(f"{n + 1}. {s}" for n, s in enumerate(slots)),
        schema=schema(GapItemsOut),
        validate=parser(GapItemsOut, check),
        tier="authoring",
    )
    key = artifact_key("gaps", GAP_PROMPT, context, slots)
    items = (await runner.call(base, key))["output"]["items"]
    problems = {n: check_gap_item(item, ids) for n, item in enumerate(items)}
    details: dict[int, list[str]] = {n: list(found) for n, found in problems.items()}
    for verdict in await _critic(runner, context, items):
        if not verdict["ok"]:
            problems[verdict["index"]].append(f"critic: {verdict['category']}")
            details[verdict["index"]].append(f"{verdict['category']}: {verdict['detail']}")
    flagged = [n for n, found in problems.items() if found]
    if flagged:
        repaired = await _repair(runner, context, items, flagged, details, slots)
        for n, item in zip(flagged, repaired, strict=True):
            items[n] = item
            problems[n] = check_gap_item(item, ids)
    return {
        "items": [[n, item] for n, item in enumerate(items) if not problems[n]],
        "hidden": [[n, problems[n]] for n in range(len(items)) if problems[n]],
        "repaired": flagged,
    }


async def _critic(runner: StepRunner, context: str, items: list[dict]) -> list[dict]:
    def check(output: CriticOut) -> None:
        if sorted(v.index for v in output.verdicts) != list(range(len(items))):
            raise ValueError("give one verdict per item index")

    request = ModelRequest(
        step="gap-critic",
        instructions=CRITIC,
        context=context,
        prompt="Items:\n" + "\n".join(f"[{n}] {item}" for n, item in enumerate(items)),
        schema=schema(CriticOut),
        validate=parser(CriticOut, check),
        max_tokens=4_000,
        tier="review",
    )
    key = artifact_key("gap-critic", CRITIC_PROMPT, context, items)
    return (await runner.call(request, key))["output"]["verdicts"]


async def _repair(runner, context, items, flagged, details, slots) -> list[dict]:
    wanted = [slots[n] for n in flagged]

    def check(output: GapItemsOut) -> None:
        if len(output.items) != len(flagged):
            raise ValueError(f"return exactly {len(flagged)} repaired items")

    prompt = "Repair these items; keep each slot. Findings follow each item.\n" + "\n".join(
        f"[{slots[n]}] {items[n]}\nFindings: {'; '.join(details[n])}" for n in flagged
    )
    request = ModelRequest(
        step="gap-repair",
        instructions=INSTRUCTIONS,
        context=context,
        prompt=prompt + "\nSlots: " + ", ".join(wanted),
        schema=schema(GapItemsOut),
        validate=parser(GapItemsOut, check),
        tier="authoring",
    )
    key = artifact_key("gap-repair", REPAIR_PROMPT, context, prompt)
    # A saved repair with garbled math is redone; kept if no model can (then hidden).
    lenient = parser(GapItemsOut, check, text=False)
    return (await runner.call(request, key, tolerate=lenient))["output"]["items"]


def _context(concept: dict, excerpts: dict[str, str], language: str) -> str:
    lines = [
        language_line(language),
        f"Concept: {concept['title']} ({concept['kind']})",
        concept["summary"],
        "",
    ]
    for ref, text in excerpts.items():
        lines += [f"=== excerpt {ref} ===", text]
    return "\n".join(lines)
