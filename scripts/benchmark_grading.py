#!/usr/bin/env python3
"""Grader model ablation on a real course: which model, effort and context grade correctly.

Opt-in, costs money, never part of CI. Builds answers with known per-criterion verdicts
(`grading_bench_cases.py`), grades each with every configuration through the production
grader call, and reports per configuration:
  false credit  met where the gold label is unmet (the error that teaches wrong mastery)
  missed credit not met where the gold label is met (the error that discourages)
  uncertain     grades flagged uncertain (no credit, the learner self-marks)
  hint ok       optional: a judge model checks the correction hint names the real error
plus failures, cost per grade (official list prices) and median latency. QA passes at false
credit <= 2 %, missed credit <= 10 %, no failures and, when judged, hint ok >= 90 %.

Everything stays under --out (default tmp/grading-bench, gitignored): course text never
lands in the repository or in the usage log. Reruns reuse finished cases and grades.

    PYTHONPATH=apps/api/src python scripts/benchmark_grading.py --course ID \\
        --config openai/gpt-6-luna:low --config openai/gpt-6.2-sol:low:teach --judge
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from grading_bench_judge import PRICES, judge_hints, usage_cost  # noqa: E402

AUTHOR = "openai/gpt-6.3-astra"
JUDGE = "openai/gpt-6.3-astra"
FALSE_CREDIT_MAX, MISSED_CREDIT_MAX, HINT_OK_MIN = 0.02, 0.10, 0.90


def parse_config(text: str) -> dict:
    model, effort, *rest = text.split(":") + ["low"] * (":" not in text)
    return {"model": model, "effort": effort, "teach": "teach" in rest, "slug": text.replace("/", "_").replace(":", "-")}


def native(model: str, effort: str, workspace: Path):
    from lecturepilot.core.models import ProviderCapability
    from lecturepilot.llm.model_usage import ModelUsageRecorder
    from lecturepilot.llm.providers import ProviderRegistry
    from lecturepilot.study_api.model_seam import NativeStructuredModel

    settings = ProviderRegistry.from_env(model).require_ready(
        [ProviderCapability.CHAT, ProviderCapability.STRUCTURED_JSON]
    )
    workspace.mkdir(parents=True, exist_ok=True)
    return NativeStructuredModel(ModelUsageRecorder(workspace), settings=settings, effort=effort)


async def grade_all(store, course_id: str, cases: list[dict], config: dict, out: Path) -> None:
    from lecturepilot.study_api.answers import StoredAnswer
    from lecturepilot.study_api.grade_teaching import teaching_context
    from lecturepilot.study_api.grader import grade_call

    path = out / "runs" / f"{config['slug']}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["case"] for line in path.read_text().splitlines()} if path.exists() else set()
    model = native(config["model"], config["effort"], out / "usage" / config["slug"])
    teaching: dict[str, str] = {}
    gate = asyncio.Semaphore(8)

    async def one(case: dict) -> None:
        item = store.item(course_id, case["item"], case["revision"])
        if config["teach"] and item.id not in teaching:
            teaching[item.id] = teaching_context(store, course_id, item)
        call = grade_call(item, StoredAnswer(markdown=case["answer"]), [], teaching=teaching.get(item.id, ""))
        row: dict = {"case": case["case"]}
        async with gate:
            start = time.monotonic()
            try:
                output = (await model.complete(call)).output
                row |= {
                    "verdicts": {v["criterion_id"]: v["outcome"] for v in output["verdicts"]},
                    "uncertain": output["uncertain"],
                    "named_error": output["named_error"],
                    "correction_hint": output["correction_hint"],
                }
            except Exception as error:
                row["error"] = f"{type(error).__name__}: {str(error)[:160]}"
            row["latency_ms"] = round((time.monotonic() - start) * 1000)
        with path.open("a") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    await asyncio.gather(*(one(c) for c in cases if c["case"] not in done))


def load_rows(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {r["case"]: r for r in map(json.loads, path.read_text().splitlines())}


def gold_of(cases: list[dict], out: Path) -> dict[str, dict[str, str]]:
    fixes = json.loads((out / "adjudicated.json").read_text()) if (out / "adjudicated.json").exists() else {}
    return {c["case"]: {**c["gold"], **fixes.get(c["case"], {})} for c in cases}


def metrics(cases: list[dict], gold: dict, config: dict, out: Path) -> dict:
    rows = load_rows(out / "runs" / f"{config['slug']}.jsonl")
    fc = fc_n = mc = mc_n = unc = fails = 0
    for case in cases:
        row = rows.get(case["case"])
        if row is None or "error" in row:
            fails += 1
            continue
        unc += bool(row["uncertain"])
        for cid, label in gold[case["case"]].items():
            met = row["verdicts"].get(cid) == "met"
            if label == "unmet":
                fc_n += 1
                fc += met
            else:
                mc_n += 1
                mc += not met
    graded = max(1, len(cases) - fails)
    judged = load_rows(out / "judge" / f"{config['slug']}.jsonl")
    ok = [r["ok"] for r in judged.values() if "ok" in r]
    latencies = [r["latency_ms"] for r in rows.values() if "error" not in r]
    cost = usage_cost(out / "usage" / config["slug"] / "model-usage.jsonl")
    result = {
        "config": config["slug"],
        "cases": len(cases),
        "failures": fails,
        "false_credit": fc / max(1, fc_n),
        "missed_credit": mc / max(1, mc_n),
        "uncertain": unc / graded,
        "hint_ok": (sum(ok) / len(ok)) if ok else None,
        "usd_per_grade": cost / max(1, len(rows)),
        "p50_s": statistics.median(latencies) / 1000 if latencies else None,
    }
    result["qa_pass"] = (
        fails == 0
        and result["false_credit"] <= FALSE_CREDIT_MAX
        and result["missed_credit"] <= MISSED_CREDIT_MAX
        and (result["hint_ok"] is None or result["hint_ok"] >= HINT_OK_MIN)
    )
    return result


def disputes(cases: list[dict], gold: dict, configs: list[dict], out: Path) -> list[dict]:
    """Criteria where at least two configurations contradict the gold label: review these by
    hand and record corrections in adjudicated.json ({case: {criterion: met|unmet}})."""
    runs = [load_rows(out / "runs" / f"{c['slug']}.jsonl") for c in configs]
    found = []
    for case in cases:
        for cid, label in gold[case["case"]].items():
            against = [
                r[case["case"]]["verdicts"].get(cid)
                for r in runs
                if "verdicts" in r.get(case["case"], {})
            ]
            flips = sum((v == "met") != (label == "met") for v in against)
            if flips >= 2:
                found.append({"case": case["case"], "criterion": cid, "gold": label, "against": flips, "of": len(against)})
    return found


async def main_async(args) -> None:
    from lecturepilot.core.local_owner import LocalContext
    from lecturepilot.core.local_workspace import workspace_root
    from lecturepilot.core.storage_layout import StorageLayout
    from lecturepilot.study_api.store import StudyStore
    from grading_bench_cases import build_cases

    out = args.out.resolve()
    store = StudyStore(StorageLayout(workspace_root()), LocalContext().user_id, "grading-bench")
    author = native(AUTHOR, "high", out / "usage" / "author")
    cases = await build_cases(store, args.course, author, args.items, args.seed, out / "cases.jsonl")
    print(f"{len(cases)} cases from {len({c['item'] for c in cases})} items")
    configs = [parse_config(text) for text in args.config]
    for config in configs:
        if config["model"].split("/", 1)[1] not in PRICES:
            raise SystemExit(f"no list price for {config['model']}; add it to PRICES first")
        await grade_all(store, args.course, cases, config, out)
    gold = gold_of(cases, out)
    if args.judge:  # hints only matter where the verdicts already pass: judging costs most
        judge = native(JUDGE, "low", out / "usage" / "judge")
        for config in configs:
            if metrics(cases, gold, config, out)["qa_pass"]:
                await judge_hints(store, args.course, cases, config, judge, out)
    results = [metrics(cases, gold, c, out) for c in configs]
    (out / "report.json").write_text(json.dumps(results, indent=2))
    print(f"{'config':44} {'fail':>4} {'falseCr':>7} {'missCr':>7} {'uncert':>6} {'hintOk':>6} {'$/grade':>8} {'p50 s':>5}  QA")
    for r in sorted(results, key=lambda r: r["usd_per_grade"]):
        hint = f"{r['hint_ok']:.0%}" if r["hint_ok"] is not None else "-"
        print(
            f"{r['config']:44} {r['failures']:>4} {r['false_credit']:>7.1%} {r['missed_credit']:>7.1%} "
            f"{r['uncertain']:>6.0%} {hint:>6} {r['usd_per_grade']:>8.4f} {r['p50_s'] or 0:>5.1f}  {'pass' if r['qa_pass'] else 'FAIL'}"
        )
    found = disputes(cases, gold, configs, out)
    (out / "disputes.json").write_text(json.dumps(found, indent=2))
    print(f"{len(found)} gold labels contradicted by two or more configurations: {out / 'disputes.json'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--course", required=True)
    parser.add_argument("--config", action="append", required=True, help="provider/model:effort[:teach]")
    parser.add_argument("--items", type=int, default=24)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--judge", action="store_true", help="judge correction hints (costs more)")
    parser.add_argument("--out", type=Path, default=Path("tmp/grading-bench"))
    args = parser.parse_args()
    from lecturepilot.runtime_env import load_project_env

    load_project_env()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
