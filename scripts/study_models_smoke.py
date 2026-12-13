#!/usr/bin/env python3
"""Opt-in live smoke run of the study model calls on synthetic data. Not part of CI.

Sends one hint, one rubric grade, one lesson and one tutor turn through the native
provider path (LECTUREPILOT_MODEL plus its API key) so provider acceptance of the strict
output schemas and the backend validators are exercised end to end. Uses no course
material and prints only stages, pass/fail and token totals. Costs a few cents.

    PYTHONPATH=apps/api/src python scripts/study_models_smoke.py [--workspace DIR]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import tempfile
from pathlib import Path

STEM = "Compute the derivative of f(x) = x^2 sin(x) and name the rule you use."
REFERENCE = "By the product rule, f'(x) = 2x sin(x) + x^2 cos(x)."
EXCERPT = (
    "The product rule: (uv)' = u'v + uv'. It applies when a function is a product."
)


def _item():
    from lecturepilot.study.items import Anchor, Item, ItemPrivate, RubricCriterion

    return Item(
        id="smoke-one",
        revision=1,
        family_id="fam-smoke",
        concept_ids=["c-product"],
        form="free_response",
        origin="generated",
        est_minutes=4,
        stem=STEM,
        anchors=[Anchor(material_digest="d" * 64, page=1)],
        private=ItemPrivate(
            reference=REFERENCE,
            criteria=[
                RubricCriterion(id="k1", text="Names the product rule", points=1.0),
                RubricCriterion(
                    id="k2", text="Gives 2x sin(x) + x^2 cos(x)", points=1.0
                ),
            ],
            criteria_source="reference",
        ),
    )


async def _run(workspace: Path) -> None:
    from lecturepilot.llm.model_usage import ModelUsageRecorder
    from lecturepilot.study.knowledge import Concept
    from lecturepilot.study_api.answers import StoredAnswer
    from lecturepilot.study_api.grader import grade_call
    from lecturepilot.study_api.help_content import hint_call
    from lecturepilot.study_api.lessons import Excerpt, LessonInputs, lesson_call
    from lecturepilot.study_api.model_seam import TutorCall, TutorTools, native_models

    recorder = ModelUsageRecorder(workspace)
    models = native_models(recorder)
    item = _item()
    concept = Concept(
        id="c-product",
        title="Product rule",
        summary="Differentiate products",
        kind="procedure",
        exam_weight=1.0,
        weight_basis="unknown",
    )
    inputs = LessonInputs(
        concept=concept,
        language="en",
        excerpts=[Excerpt("d" * 64, 1, "calculus.pdf", EXCERPT)],
        candidates={item.id: item},
        guarded=[item],
        revision="smoke",
    )
    answer = StoredAnswer(markdown="Product rule: 2x sin(x) - x^2 cos(x)")
    calls = {
        "hint": hint_call(item),
        "grade": grade_call(item, answer, []),
        "lesson": lesson_call(inputs),
    }
    failures = 0
    for name, call in calls.items():
        try:
            reply = await models.structured.complete(call)
            print(f"{name}: ok ({reply.model}, keys: {sorted(reply.output)})")
        except Exception as error:  # report every stage, then fail the run
            failures += 1
            print(f"{name}: FAILED {type(error).__name__}: {str(error)[:200]}")
    tools = TutorTools(read_page=lambda digest, page: EXCERPT, search=lambda query: [])
    turn = TutorCall(
        "Be brief.", f"Topic: {concept.title}", [], "Why does it work?", tools
    )
    try:
        events = [e async for e in models.tutor.stream(turn)]
        print(f"tutor: ok ({sum(e.get('type') == 'delta' for e in events)} deltas)")
    except Exception as error:
        failures += 1
        print(f"tutor: FAILED {type(error).__name__}: {str(error)[:200]}")
    log = recorder.path.read_text() if recorder.path.exists() else ""
    rows = [json.loads(line) for line in log.splitlines() if line]
    tokens = sum(r.get("total_tokens") or 0 for r in rows)
    print(f"requests: {len(rows)}, tokens: {tokens}, usage log: {recorder.path}")
    if failures:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--workspace", type=Path, help="usage log folder (default: temporary)"
    )
    args = parser.parse_args()
    from lecturepilot.runtime_env import load_project_env

    load_project_env()
    workspace = args.workspace.resolve() if args.workspace else Path(tempfile.mkdtemp())
    workspace.mkdir(parents=True, exist_ok=True)
    asyncio.run(_run(workspace))


if __name__ == "__main__":
    main()
