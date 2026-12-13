"""Step 3: reserve a sealed past exam before any further model call.

With two or more past exams the most recent one (detected date, else a year in the filename,
else path order) is sealed by default. With exactly one, the decision stays pending so the
owner can choose; until then the paper is quarantined like a sealed one (isolated extraction,
hidden from every learner-facing read), because a seen question cannot be unseen. A previous automatic or owner decision stays stable
while its exam still exists. Paired solutions are sealed with their exam.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from lecturepilot.study.ingest.records import SealState

_YEAR = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")
_SOLUTIONS = {"solution", "past_exam_solution"}
_TERM = re.compile(r"(?i)(?:ss|ws|sose|wise|sommer|winter)[ _-]?(\d{2})(?!\d)")


@dataclass(frozen=True)
class SealCandidate:
    path: str
    role: str
    pairs_with: str | None
    detected_date: str | None


def recency(candidate: SealCandidate, order: int) -> tuple:
    if candidate.detected_date:
        parts = [int(p) for p in candidate.detected_date.split("-")]
        return (1, *parts, *[0] * (3 - len(parts)), order)
    name = candidate.path
    years = [int(y) for y in _YEAR.findall(name)]
    years += [2000 + int(y) for y in _TERM.findall(name)]
    if years:
        return (0, max(years), 0, 0, order)
    return (-1, 0, 0, 0, order)


def decide_seal(
    candidates: list[SealCandidate], previous: SealState, owner: dict[str, bool]
) -> SealState:
    exams = [c for c in candidates if c.role == "past_exam"]
    exam_paths = {c.path for c in exams}
    kept = [p for p in previous.sealed_paths if p in exam_paths]
    if previous.decision in {"auto", "owner"} and kept:
        sealed, decision, reason = set(kept), previous.decision, previous.reason
    elif len(exams) >= 2:
        latest = max(
            enumerate(sorted(exams, key=lambda c: c.path)), key=lambda e: recency(e[1], e[0])
        )
        sealed = {latest[1].path}
        decision, reason = "auto", f"Sealed the most recent of {len(exams)} past exams."
    elif len(exams) == 1:
        sealed, decision = {exams[0].path}, "pending"
        reason = "Only one past exam: choose whether to keep it sealed for a final mock."
    else:
        sealed, decision, reason = set(), "none", "No past exam was found."
    known = {c.path for c in candidates}
    for path, value in owner.items():
        if path in known:
            (sealed.add if value else sealed.discard)(path)
            decision, reason = "owner", "Sealing was set by the owner."
    sealed = {p for p in sealed if p in exam_paths or owner.get(p)}
    return SealState(
        decision=decision, sealed_paths=sorted(sealed | _paired(candidates, sealed)), reason=reason
    )


def _paired(candidates: list[SealCandidate], sealed: set[str]) -> set[str]:
    by_path = {c.path: c for c in candidates}
    paired = set()
    for candidate in candidates:
        partner = by_path.get(candidate.pairs_with or "")
        if candidate.path in sealed:
            if partner is not None and partner.role in _SOLUTIONS:
                paired.add(partner.path)
        elif candidate.pairs_with in sealed and candidate.role in _SOLUTIONS:
            paired.add(candidate.path)
    return paired
