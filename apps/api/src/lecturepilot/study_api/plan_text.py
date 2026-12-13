"""Learner-facing text codes for plan entries (the client renders them in en/de).

Built from the entry's structured fields, never from the planner's English reason. Entries
with `hide_method_title` get neutral codes with a running number: no method, concept title,
family id or error type ("Mixed problem 3"). Codes and parameters: docs/study-plan-codes.md.
"""

from __future__ import annotations

from lecturepilot.study.plan_models import PlanEntry, PlanNote, note

NAMED = frozenset({"mock", "sealed_mock", "error_review"})  # hidden, yet named by their kind


def entry_note(
    entry: PlanEntry, *, number: int, title: str, started: str, check: tuple[int, int] = (1, 1)
) -> PlanNote:
    kind = entry.kind
    if kind == "resume":
        code = "resume_hidden" if entry.hide_method_title else "resume"
        return note(code, started=started)
    if kind == "learn":
        return note("learn" if entry.worked_example_item_id else "learn_lesson", title=title)
    if kind in ("mock", "sealed_mock"):
        return note(kind, minutes=entry.est_minutes)
    if kind == "error_review":
        return note(kind)
    if kind == "reentry":
        return note("reentry", n=number)
    if kind == "review":
        params: dict = {"n": number, "overdue_days": entry.overdue_days or 0}
        if entry.pulled_forward:
            params["pulled_forward"] = "true"
        if entry.check_phase == "mastery":
            return note("review_mastery", step=entry.mastery_step or 1, **params)
        if entry.check_phase == "maintenance":
            return note("review_maintenance", **params)
        return note("review", **params)
    if entry.hide_method_title:
        return note("mixed", n=number)
    if kind == "placement":  # `check`: its number in delivery order and the current total
        return note(kind, title=title, step=check[0], of=check[1])
    return note(kind, title=title)  # lesson, probe


def set_note(kind: str) -> PlanNote:
    """An open mock (`mock`, `sealed`) or worksheet to resume."""
    return note(f"resume_{kind}")
