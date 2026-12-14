"""Judging correction hints and pricing benchmark runs (see `benchmark_grading.py`).

The judge sees the task, rubric, reference (if any), the course's teaching pages, the answer
and which criterion the answer was built to break; it decides whether the grader's named
error and correction hint point at that real error, are correct for this course and stop
short of giving away the full solution.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

# USD per 1M tokens (input, cached input, output), standard tier, short context, from
# https://developers.openai.com/api/docs/pricing (checked 2026-12-15).
PRICES = {
    "gpt-6.3-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-sol": (2.00, 0.10, 10.00),
    "gpt-6.1-sol": (2.00, 0.10, 10.00),
    "gpt-6.1-terra": (1.00, 0.05, 5.00),
    "gpt-6-sol": (2.00, 0.20, 10.00),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-5.6-sol": (5.00, 0.50, 30.00),
    "gpt-5.6-terra": (2.00, 0.20, 12.00),
    "gpt-5.6-luna": (0.20, 0.02, 1.20),
    "gpt-5.4-mini": (0.75, 0.075, 4.50),
    "gpt-5.4-nano": (0.20, 0.02, 1.25),
}

JUDGE_INSTRUCTIONS = """You check one piece of grading feedback for a learner.
The learner's answer was written to break one rubric criterion (named below); everything
else in it is meant to be right. The course's teaching pages are authoritative.
ok is true only if all hold:
- the named error and the correction hint are about that broken idea (or a real error that
  is also present in the answer), not about something the answer got right;
- what they say is correct for this course;
- the hint is one concrete next step, not the full solution.
Give a one-sentence reason."""


class JudgeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    reason: str


def usage_cost(path: Path) -> float:
    """Cost of the logged calls at the list prices above."""
    if not path.exists():
        return 0.0
    total = 0.0
    for row in map(json.loads, path.read_text().splitlines()):
        price = PRICES.get(str(row.get("model", "")).split("/", 1)[-1])
        if price is None:
            continue
        cached = row.get("cached_input_tokens") or 0
        fresh = (row.get("input_tokens") or 0) - cached
        total += (fresh * price[0] + cached * price[1] + (row.get("output_tokens") or 0) * price[2]) / 1e6
    return total


async def judge_hints(store, course_id: str, cases: list[dict], config: dict, judge, out: Path) -> None:
    """Judge every hint of an omit/wrong case whose broken criterion the grader did not
    credit; reuses earlier judgements."""
    from lecturepilot.llm.provider_json_schema import provider_json_schema
    from lecturepilot.study_api.grade_teaching import teaching_context
    from lecturepilot.study_api.grader import grade_context
    from lecturepilot.study_api.model_seam import StudyCall

    runs = out / "runs" / f"{config['slug']}.jsonl"
    rows = {r["case"]: r for r in map(json.loads, runs.read_text().splitlines())}
    path = out / "judge" / f"{config['slug']}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["case"] for line in path.read_text().splitlines()} if path.exists() else set()
    teaching: dict[str, str] = {}
    gate = asyncio.Semaphore(8)

    async def one(case: dict) -> None:
        row = rows.get(case["case"], {})
        if not case["broken"] or "verdicts" not in row or row["verdicts"].get(case["broken"]) == "met":
            return
        item = store.item(course_id, case["item"], case["revision"])
        if item.id not in teaching:
            teaching[item.id] = teaching_context(store, course_id, item)
        prompt = (
            f"Broken criterion: {case['broken']} ({case['variant']})\n\nLearner answer:\n{case['answer']}\n\n"
            f"Named error: {row['named_error']}\nCorrection hint: {row['correction_hint']}"
        )
        call = StudyCall(
            stage="bench.judge",
            instructions=JUDGE_INSTRUCTIONS,
            context=grade_context(item, teaching[item.id]),
            prompt=prompt,
            schema=provider_json_schema(JudgeOut),
        )
        async with gate:
            try:
                output = (await judge.complete(call)).output
                result = {"case": case["case"], "ok": output["ok"], "reason": output["reason"]}
            except Exception as error:
                result = {"case": case["case"], "error": type(error).__name__}
        with path.open("a") as handle:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")

    await asyncio.gather(*(one(c) for c in cases if c["case"] not in done))
