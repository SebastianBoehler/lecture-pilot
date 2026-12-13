"""Step 5e: exam weight per concept with its basis (deterministic heuristic).

Basis by priority: past-exam points (normalised per paper, averaged over papers), else the
share of exercise items, else source emphasis, else unknown. Lower-priority bases are scaled
down so a concept examined in past papers outranks one that is only practised or taught.
"""

from __future__ import annotations

from dataclasses import dataclass

TIER = {
    "past_exam_points": 1.0,
    "exercise_frequency": 0.5,
    "source_emphasis": 0.25,
    "unknown": 0.1,
}


@dataclass(frozen=True)
class WeightItem:
    origin: str
    material: str
    points: float | None
    concept_ids: tuple[str, ...]


def exam_weights(
    concept_ids: list[str], items: list[WeightItem], emphasis: dict[str, float]
) -> dict[str, tuple[float, str]]:
    exam = _past_exam_shares(items)
    exercise = _exercise_shares(items)
    total_emphasis = sum(emphasis.get(c, 0.0) for c in concept_ids)
    result: dict[str, tuple[float, str]] = {}
    for cid in concept_ids:
        if exam.get(cid, 0.0) > 0:
            share, basis = exam[cid], "past_exam_points"
        elif exercise.get(cid, 0.0) > 0:
            share, basis = exercise[cid], "exercise_frequency"
        elif emphasis.get(cid, 0.0) > 0 and total_emphasis > 0:
            share, basis = emphasis[cid] / total_emphasis, "source_emphasis"
        else:
            share, basis = 1.0 / max(1, len(concept_ids)), "unknown"
        result[cid] = (round(TIER[basis] * share, 6), basis)
    return result


def _past_exam_shares(items: list[WeightItem]) -> dict[str, float]:
    papers: dict[str, list[WeightItem]] = {}
    for item in items:
        if item.origin == "past_exam" and item.concept_ids:
            papers.setdefault(item.material, []).append(item)
    shares: dict[str, float] = {}
    for paper in papers.values():
        use_points = all(i.points for i in paper)
        total = sum((i.points or 0.0) if use_points else 1.0 for i in paper)
        for item in paper:
            value = ((item.points or 0.0) if use_points else 1.0) / total
            for cid in item.concept_ids:
                shares[cid] = shares.get(cid, 0.0) + value / len(item.concept_ids) / len(papers)
    return shares


def _exercise_shares(items: list[WeightItem]) -> dict[str, float]:
    exercises = [i for i in items if i.origin == "exercise_sheet" and i.concept_ids]
    shares: dict[str, float] = {}
    for item in exercises:
        for cid in item.concept_ids:
            shares[cid] = shares.get(cid, 0.0) + 1.0 / len(item.concept_ids) / len(exercises)
    return shares
