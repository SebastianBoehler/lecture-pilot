#!/usr/bin/env python3
"""Lesson model ablation on a real course: which model writes lessons that teach correctly.

Opt-in, costs money, never part of CI. Generates the lessons of sampled topics (the first
topics in the course's teaching order, where a beginner starts, plus a random spread) with
every configuration through the production lesson call. A strong judge then reads each
lesson next to the course pages it was written from and lists its problems:
  critical  a false statement, or one that contradicts the course's definitions
  minor     notation that differs from the course, a prerequisite used without explanation,
            or a step too advanced for a first lesson
QA passes at <= 5 % of lessons with a critical problem and no failed generation.

Everything stays under --out (default tmp/lesson-bench, gitignored).

    PYTHONPATH=apps/api/src python scripts/benchmark_lessons.py --course ID \\
        --config openai/gpt-6-luna:low --config openai/gpt-6.2-sol:low
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

sys.path.insert(0, str(Path(__file__).parent))
from benchmark_grading import native, parse_config  # noqa: E402
from grading_bench_judge import PRICES, usage_cost  # noqa: E402

JUDGE = "openai/gpt-6.3-astra"
CRITICAL_MAX = 0.05

JUDGE_INSTRUCTIONS = """You review one lesson written for a beginner of a university course.
The course's own pages are authoritative for definitions, notation and conventions.
List every problem in the lesson:
- critical: a statement that is false, or that contradicts the course pages (a different
  definition, a wrong formula, a wrong condition or example);
- minor: notation that differs from the course pages, a prerequisite used without any
  explanation, or a step clearly too advanced for a first lesson on the topic.
Quote the lesson's words for each. Do not list matters of style. An empty list is fine."""


class ProblemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity: Literal["critical", "minor"]
    quote: str
    explanation: str


class ReviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    problems: list[ProblemOut]


def sample_concepts(store, course_id: str, count: int, seed: int) -> list[str]:
    from lecturepilot.study.course_order import material_ranks, position, teaching_order

    snapshot = store.require_snapshot(course_id)
    ranks = material_ranks(snapshot.materials)
    taught = [c for c in snapshot.concepts if any(a.material_digest in ranks for a in c.anchors)]
    places = {c.id: position(((a.material_digest, a.page) for a in c.anchors), ranks) for c in taught}
    order = teaching_order({c.id: c.prerequisites for c in taught}, places)
    first = order[: count // 2]
    rest = [c for c in order if c not in first]
    random.Random(seed).shuffle(rest)
    return first + rest[: count - len(first)]


async def run_config(store, course_id: str, concepts: list[str], config: dict, out: Path) -> None:
    from lecturepilot.study_api.lessons import lesson_call, lesson_inputs

    path = out / "lessons" / f"{config['slug']}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["concept"] for line in path.read_text().splitlines()} if path.exists() else set()
    model = native(config["model"], config["effort"], out / "usage" / config["slug"])
    gate = asyncio.Semaphore(6)

    async def one(concept_id: str) -> None:
        inputs = lesson_inputs(store, course_id, concept_id)
        row: dict = {"concept": concept_id}
        async with gate:
            start = time.monotonic()
            try:
                row["markdown"] = (await model.complete(lesson_call(inputs))).output["markdown"]
            except Exception as error:
                row["error"] = f"{type(error).__name__}: {str(error)[:160]}"
            row["latency_ms"] = round((time.monotonic() - start) * 1000)
        with path.open("a") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    await asyncio.gather(*(one(c) for c in concepts if c not in done))


async def review(store, course_id: str, config: dict, judge, out: Path) -> None:
    from lecturepilot.llm.provider_json_schema import provider_json_schema
    from lecturepilot.study_api.lessons import concept_excerpts
    from lecturepilot.study_api.model_seam import StudyCall

    lessons = [json.loads(line) for line in (out / "lessons" / f"{config['slug']}.jsonl").read_text().splitlines()]
    path = out / "reviews" / f"{config['slug']}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["concept"] for line in path.read_text().splitlines()} if path.exists() else set()
    snapshot = store.require_snapshot(course_id)
    gate = asyncio.Semaphore(6)

    async def one(lesson: dict) -> None:
        concept = snapshot.concept(lesson["concept"])
        pages = concept_excerpts(store, course_id, concept)
        context = "Course pages:\n\n" + "\n\n".join(f"[{e.path} p.{e.page}]\n{e.text}" for e in pages)
        call = StudyCall(
            stage="bench.lesson-review",
            instructions=JUDGE_INSTRUCTIONS,
            context=context,
            prompt=f"Topic: {concept.title}\n\nLesson:\n\n{lesson['markdown']}",
            schema=provider_json_schema(ReviewOut),
        )
        async with gate:
            try:
                row = {"concept": lesson["concept"], **(await judge.complete(call)).output}
            except Exception as error:
                row = {"concept": lesson["concept"], "error": type(error).__name__}
        with path.open("a") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    await asyncio.gather(*(one(x) for x in lessons if "markdown" in x and x["concept"] not in done))


def metrics(concepts: list[str], config: dict, out: Path) -> dict:
    read = lambda p: [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []  # noqa: E731
    lessons = {r["concept"]: r for r in read(out / "lessons" / f"{config['slug']}.jsonl")}
    reviews = [r for r in read(out / "reviews" / f"{config['slug']}.jsonl") if "problems" in r]
    failures = sum("markdown" not in lessons.get(c, {}) for c in concepts)
    critical = [sum(p["severity"] == "critical" for p in r["problems"]) for r in reviews]
    minor = [sum(p["severity"] == "minor" for p in r["problems"]) for r in reviews]
    latencies = [r["latency_ms"] for r in lessons.values() if "markdown" in r]
    share = sum(n > 0 for n in critical) / max(1, len(reviews))
    return {
        "config": config["slug"],
        "lessons": len(concepts),
        "failures": failures,
        "with_critical": share,
        "critical_total": sum(critical),
        "minor_per_lesson": statistics.mean(minor) if minor else None,
        "usd_per_lesson": usage_cost(out / "usage" / config["slug"] / "model-usage.jsonl") / max(1, len(lessons)),
        "p50_s": statistics.median(latencies) / 1000 if latencies else None,
        "qa_pass": failures == 0 and share <= CRITICAL_MAX,
    }


async def main_async(args) -> None:
    from lecturepilot.core.local_owner import LocalContext
    from lecturepilot.core.local_workspace import workspace_root
    from lecturepilot.core.storage_layout import StorageLayout
    from lecturepilot.study_api.store import StudyStore

    out = args.out.resolve()
    store = StudyStore(StorageLayout(workspace_root()), LocalContext().user_id, "lesson-bench")
    concepts = sample_concepts(store, args.course, args.concepts, args.seed)
    configs = [parse_config(text) for text in args.config]
    judge = native(JUDGE, args.judge_effort, out / "usage" / "judge")
    for config in configs:
        if config["model"].split("/", 1)[1] not in PRICES:
            raise SystemExit(f"no list price for {config['model']}")
        await run_config(store, args.course, concepts, config, out)
        await review(store, args.course, config, judge, out)
    results = [metrics(concepts, c, out) for c in configs]
    (out / "report.json").write_text(json.dumps(results, indent=2))
    print(f"{'config':36} {'fail':>4} {'critical':>8} {'minor/l':>7} {'$/lesson':>8} {'p50 s':>5}  QA")
    for r in sorted(results, key=lambda r: r["usd_per_lesson"]):
        print(
            f"{r['config']:36} {r['failures']:>4} {r['with_critical']:>8.0%} {r['minor_per_lesson'] or 0:>7.1f} "
            f"{r['usd_per_lesson']:>8.4f} {r['p50_s'] or 0:>5.1f}  {'pass' if r['qa_pass'] else 'FAIL'}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--course", required=True)
    parser.add_argument("--config", action="append", required=True, help="provider/model:effort")
    parser.add_argument("--concepts", type=int, default=16)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--judge-effort", default="medium")
    parser.add_argument("--out", type=Path, default=Path("tmp/lesson-bench"))
    args = parser.parse_args()
    from lecturepilot.runtime_env import load_project_env

    load_project_env()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
