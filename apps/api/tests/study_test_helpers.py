"""Builders for study-core tests: compact knowledge snapshots and event streams."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from lecturepilot.study.events import (
    AnswerCommitted,
    ConfidenceRated,
    CorrectionSubmitted,
    CriterionVerdict,
    Graded,
    HelpOpened,
    ItemIssued,
    ReferenceRevealed,
    SelfMarkSkipped,
    StudyEvent,
)
from lecturepilot.study.knowledge import (
    Concept,
    Course,
    Item,
    ItemPrivate,
    KnowledgeSnapshot,
    RubricCriterion,
)

UTC = timezone.utc
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
COURSE = "c1"


def concept(cid: str, weight: float = 1.0, **extra: Any) -> Concept:
    return Concept(
        id=cid,
        title=cid.upper(),
        summary=f"Summary of {cid}",
        kind=extra.pop("kind", "procedure"),
        exam_weight=weight,
        weight_basis=extra.pop("weight_basis", "past_exam_points"),
        **extra,
    )


def item(
    iid: str,
    concepts: list[str],
    *,
    family: str | None = None,
    form: str = "free_response",
    origin: str = "exercise_sheet",
    revision: int = 1,
    criteria: tuple[str, ...] = ("k1",),
    est: int = 6,
    status: str = "active",
    **extra: Any,
) -> Item:
    private = ItemPrivate(
        reference=f"SECRET-REF-{iid}",
        criteria=[RubricCriterion(id=c, text=f"criterion {c}", points=1.0) for c in criteria],
        criteria_source="reference",
        worked_solution=f"SECRET-WORKED-{iid}",
        **extra.pop("private", {}),
    )
    return Item(
        id=iid,
        revision=revision,
        family_id=family or f"fam-{iid}",
        concept_ids=concepts,
        form=form,
        origin=origin,
        est_minutes=est,
        stem=extra.pop("stem", f"Stem of {iid}"),
        status=status,
        private=private,
        **extra,
    )


def knowledge(concepts: list[Concept], items: list[Item], **extra: Any) -> KnowledgeSnapshot:
    return KnowledgeSnapshot(
        course_id=COURSE, revision="k1", concepts=concepts, items=items, **extra
    )


def course(exam: date | None, cid: str = COURSE, **extra: Any) -> Course:
    return Course(id=cid, title=cid, language="en", exam_date=exam, **extra)


class Stream:
    """Accumulates events with monotonically increasing ids."""

    def __init__(self, course_id: str = COURSE) -> None:
        self.course_id = course_id
        self.events: list[StudyEvent] = []
        self._n = 0

    def _base(self, ts: datetime, item_id: str | None, revision: int | None) -> dict[str, Any]:
        self._n += 1
        return {
            "event_id": f"e{self._n:04d}",
            "ts": ts,
            "course_id": self.course_id,
            "item_id": item_id,
            "item_revision": revision,
            "session_id": "s1",
        }

    def attempt(
        self,
        attempt_id: str,
        item_id: str,
        ts: datetime,
        *,
        met: tuple[str, ...] | None = ("k1",),
        unmet: tuple[str, ...] = (),
        revision: int = 1,
        mode: str = "new",
        help_level: str | None = None,
        help_source: str | None = None,
        confidence: int | None = None,
        grader: str = "model",
        uncertain: bool = False,
        could_not_start: bool = False,
        named_error: str | None = None,
        finish: bool = True,
        issue: dict[str, Any] | None = None,
        outcomes: dict[str, str] | None = None,
        elapsed_s: int = 300,
        commit: dict[str, Any] | None = None,
    ) -> str:
        """Issue, optionally help, commit, rate and grade one attempt. With `finish` the
        learner also reveals, skips the self-mark and corrects a wrong answer, so the
        attempt leaves no step open (`study.workflow`)."""
        self.events.append(
            ItemIssued(
                **self._base(ts, item_id, revision),
                attempt_id=attempt_id,
                mode=mode,
                **(issue or {}),
            )
        )
        if help_level:
            self.events.append(
                HelpOpened(
                    **self._base(ts + timedelta(minutes=1), item_id, revision),
                    attempt_id=attempt_id,
                    level=help_level,
                    before_commit=True,
                    source_item_id=help_source,
                )
            )
        commit_ts = ts + timedelta(minutes=5)
        self.events.append(
            AnswerCommitted(
                **self._base(commit_ts, item_id, revision),
                attempt_id=attempt_id,
                answer_ref=f"answers/{attempt_id}/answer.md",
                could_not_start=could_not_start,
                elapsed_s=elapsed_s,
                **(commit or {}),
            )
        )
        if confidence is not None:
            self.events.append(
                ConfidenceRated(
                    **self._base(commit_ts + timedelta(seconds=10), item_id, revision),
                    attempt_id=attempt_id,
                    confidence=confidence,
                )
            )
        if met is not None and not could_not_start:
            self.grade(
                attempt_id,
                item_id,
                commit_ts + timedelta(minutes=1),
                met,
                unmet,
                revision=revision,
                grader=grader,
                uncertain=uncertain,
                named_error=named_error,
                outcomes=outcomes,
            )
        if finish:
            self._finish(
                attempt_id,
                item_id,
                revision,
                commit_ts,
                wrong=bool(unmet) or "unmet" in (outcomes or {}).values(),
            )
        return attempt_id

    def _finish(self, attempt_id: str, item_id: str, revision: int, at, *, wrong: bool) -> None:
        later = at + timedelta(seconds=30)
        common = {"attempt_id": attempt_id}
        self.events.append(ReferenceRevealed(**self._base(later, item_id, revision), **common))
        self.events.append(SelfMarkSkipped(**self._base(later, item_id, revision), **common))
        if wrong:
            done = at + timedelta(minutes=2)
            self.events.append(
                CorrectionSubmitted(**self._base(done, item_id, revision), **common, success=True)
            )

    def grade(
        self,
        attempt_id: str,
        item_id: str,
        ts: datetime,
        met: tuple[str, ...],
        unmet: tuple[str, ...] = (),
        *,
        revision: int = 1,
        grader: str = "model",
        uncertain: bool = False,
        named_error: str | None = None,
        outcomes: dict[str, str] | None = None,
    ) -> None:
        """`outcomes` (criterion id -> met|unmet|unclear|not_elicited) replaces met/unmet."""
        if outcomes is not None:
            met = tuple(c for c, o in outcomes.items() if o == "met")
            unmet = tuple(c for c, o in outcomes.items() if o == "unmet")
            verdicts = [
                CriterionVerdict(id=c, met=o == "met", outcome=o) for c, o in outcomes.items()
            ]
        else:
            verdicts = [CriterionVerdict(id=c, met=True) for c in met]
            verdicts += [CriterionVerdict(id=c, met=False) for c in unmet]
        self.events.append(
            Graded(
                **self._base(ts, item_id, revision),
                attempt_id=attempt_id,
                grader=grader,
                model="test-model" if grader == "model" else None,
                criteria_verdicts=verdicts,
                named_error=named_error or ("sign error" if unmet else None),
                error_severity="major" if unmet else None,
                correction_hint="fix the sign" if unmet else None,
                score=float(len(met)),
                uncertain=uncertain,
            )
        )

    def add(
        self,
        cls: type,
        ts: datetime,
        item_id: str | None = None,
        revision: int | None = None,
        **fields: Any,
    ) -> None:
        self.events.append(cls(**self._base(ts, item_id, revision), **fields))


def plan_input(
    stream: "Stream", kb: KnowledgeSnapshot, crs: Course, now: datetime, tz: str = "UTC"
):
    from lecturepilot.study.plan_models import CoursePlanInput
    from lecturepilot.study.replay import replay

    return CoursePlanInput(course=crs, knowledge=kb, state=replay(stream.events, kb, now, tz))


def plan_one(
    stream: "Stream",
    kb: KnowledgeSnapshot,
    crs: Course,
    now: datetime,
    minutes: int = 60,
    tz: str = "UTC",
):
    from lecturepilot.study.plan_models import StudyBudget
    from lecturepilot.study.planner import plan

    budget = StudyBudget(default_minutes=minutes, timezone=tz)
    return plan([plan_input(stream, kb, crs, now, tz)], now, budget).course(crs.id)


def codes(notes) -> list[str]:
    """Codes of planner notes (messages, reasons), for assertions."""
    return [n.code for n in notes]


def standard_kb(**extra: Any) -> KnowledgeSnapshot:
    """a (3) -> b (2); c (1); d (2) confusable with a. Two 2-item families per concept."""
    concepts = [
        concept("a", 3.0, confusable_with=["d"]),
        concept("b", 2.0, prerequisites=["a"]),
        concept("c", 1.0),
        concept("d", 2.0),
    ]
    items = [
        item(f"{cid}{n}", [cid], family=f"f{cid}{(n + 1) // 2}", est=4)
        for cid in "abcd"
        for n in (1, 2, 3, 4)
    ]
    return knowledge(concepts, items, **extra)
