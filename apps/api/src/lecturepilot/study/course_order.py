"""Teaching order: the sequence in which the course itself builds its topics up.

A topic's position is where it is first taught: its earliest anchor in the open teaching
material (scripts, then slides, notes and formula sheets; files in natural path order, so
`Kapitel_2` comes before `Kapitel_10`; then page). The teaching order is a topological order
of the prerequisite graph that breaks ties by that position, so nothing is taught before what
it builds on and the rest follows the lecture. Sealed material never contributes. Pure.
"""

from __future__ import annotations

import heapq
import re
from collections.abc import Iterable, Mapping

from lecturepilot.study.knowledge import Material

ROLE_RANK = {"script": 0, "slides": 1, "notes": 2, "formula_sheet": 3}
Position = tuple[int, int]


def natural_key(path: str) -> tuple:
    return tuple(int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", path))


def material_ranks(materials: Iterable[Material]) -> dict[str, int]:
    """Teaching materials (never sealed) by digest, in course order."""
    teaching = [m for m in materials if m.role in ROLE_RANK and not m.sealed]
    teaching.sort(key=lambda m: (ROLE_RANK[m.role], natural_key(m.path)))
    return {m.digest: n for n, m in enumerate(teaching)}


def position(spots: Iterable[tuple[str, int]], ranks: Mapping[str, int]) -> Position:
    """Earliest (material rank, page) among `(digest, page)` spots; untaught topics go last."""
    return min(((ranks[d], p) for d, p in spots if d in ranks), default=(len(ranks), 0))


def teaching_order(
    prerequisites: Mapping[str, Iterable[str]], positions: Mapping[str, Position]
) -> list[str]:
    """Prerequisites first, otherwise by position (then id). A cycle, which a validated graph
    never has, falls back to position order for the concepts caught in it."""
    needs = {c: {p for p in prerequisites.get(c, ()) if p in positions} for c in positions}
    dependents: dict[str, list[str]] = {c: [] for c in positions}
    for concept, required in needs.items():
        for p in required:
            dependents[p].append(concept)
    heap = [(positions[c], c) for c, required in needs.items() if not required]
    heapq.heapify(heap)
    order: list[str] = []
    while heap:
        _, concept = heapq.heappop(heap)
        order.append(concept)
        for d in dependents[concept]:
            needs[d].discard(concept)
            if not needs[d]:
                heapq.heappush(heap, (positions[d], d))
    placed = set(order)
    order += sorted((c for c in positions if c not in placed), key=lambda c: (positions[c], c))
    return order
