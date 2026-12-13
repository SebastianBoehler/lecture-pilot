"""Write the demo learner history, lessons and posters through the app's own rules.

Events go through `EventLog.append` (which checks attempt binding and phase order), answers
are stored like a commit stores them, answer-key grades come from `grade_settle`, lessons are
assembled and validated by `lessons.assemble`, posters by the poster call's validator.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from lecturepilot.core.durable_files import atomic_write_text
from lecturepilot.study.event_log import EventLog
from lecturepilot.study.events import (
    AnswerCommitted,
    CorrectionSubmitted,
    ConfidenceRated,
    Graded,
    HelpOpened,
    ItemIssued,
    ReferenceRevealed,
    SelfMarked,
)
from lecturepilot.study.grading import GRADER_POLICY
from lecturepilot.study.knowledge import KnowledgeSnapshot
from lecturepilot.study_api.answers import StoredAnswer, check_answer
from lecturepilot.study_api.attempt_meta import (
    CorrectionRecord,
    ServedHelp,
    update_meta,
)
from lecturepilot.study_api.grade_settle import deterministic
from lecturepilot.study_api.grader import graded_fields
from lecturepilot.study_api.job_records import new_generation, write_record
from lecturepilot.study_api.lesson_jobs import LESSON_FORMAT
from lecturepilot.study_api.lesson_models import (
    ComponentOut,
    LessonOut,
    SectionOut,
    SourceOut,
)
from lecturepilot.study_api.lesson_models import StepOut
from lecturepilot.study_api.lessons import assemble, concept_excerpts, lesson_inputs
from lecturepilot.study_api.poster_content import poster_call
from lecturepilot.study_api.routes_posters import TEACHING, _inputs
from lecturepilot.study_api.store import StudyStore, new_id, write_json

from demo_course_extras import HISTORY, LESSONS, POSTERS

DEMO_MODEL = "demo-fixture"


def record_history(
    store: StudyStore,
    course_id: str,
    snapshot: KnowledgeSnapshot,
    start: Callable[[int, float], datetime],
    zone: str,
) -> None:
    paths = store.paths(course_id)
    log = EventLog(paths.events)
    first_day = max(days for days, *_ in HISTORY)
    for days, hour, item_id, fields, confidence, extra in HISTORY:
        item = snapshot.item(item_id)
        assert item is not None, item_id
        issued = start(days, hour)
        attempt_id = new_id("a")
        session = f"demo-day-{days}"

        def event(cls, at: datetime, **more):
            return cls(event_id=new_id("e"), ts=at, course_id=course_id, item_id=item.id,
                       item_revision=item.revision, session_id=session, attempt_id=attempt_id,
                       **more)  # fmt: skip

        mode = "placement" if days == first_day else "new"
        log.append(event(ItemIssued, issued, mode=mode, grader_policy=GRADER_POLICY,
                         criteria_digest=item.private.criteria_digest()))  # fmt: skip
        if cue := extra.get("help"):
            at = issued + timedelta(seconds=40)
            log.append(event(HelpOpened, at, level="cue", before_commit=True))
            served = ServedHelp(level="cue", content_markdown=cue, before_commit=True,
                                at=at.isoformat())  # fmt: skip
            update_meta(paths, attempt_id, lambda m: m.help.append(served))
        answer = StoredAnswer(**fields)
        check_answer(answer, item, attempt_id, "standard")
        write_json(
            paths.answer_dir(attempt_id) / "answer.json", answer.model_dump(mode="json")
        )
        elapsed = int(item.est_minutes * 60 * 0.8)
        committed = issued + timedelta(seconds=elapsed)
        log.append(event(AnswerCommitted, committed, answer_ref=f"answers/{attempt_id}/answer.json",
                         answer_sha256=answer.digest(), could_not_start=False, elapsed_s=elapsed,
                         study_day=committed.astimezone(ZoneInfo(zone)).date(),
                         study_timezone=zone))  # fmt: skip
        log.append(
            event(
                ConfidenceRated, committed + timedelta(seconds=4), confidence=confidence
            )
        )
        grade = deterministic(item, attempt_id, "standard", answer) or _rubric_grade(
            item, extra
        )
        met = {v["id"] for v in grade["criteria_verdicts"] if v["met"]}
        score = float(sum(c.points for c in item.private.criteria if c.id in met))
        log.append(
            event(Graded, committed + timedelta(seconds=6), score=score, **grade)
        )
        log.append(event(ReferenceRevealed, committed + timedelta(seconds=20)))
        if (
            grade["grader"] == "model"
        ):  # the learner's checklist releases a rubric grade
            log.append(event(SelfMarked, committed + timedelta(seconds=60),
                             criteria_met=sorted(met)))  # fmt: skip
        if fix := extra.get("correct"):
            at = committed + timedelta(seconds=120)
            log.append(event(CorrectionSubmitted, at, success=True))
            correction = CorrectionRecord(markdown=fix[1], choice=fix[0], success=True,
                                          feedback_markdown=fix[2], at=at.isoformat())  # fmt: skip
            update_meta(
                paths, attempt_id, lambda m: setattr(m, "correction", correction)
            )


def _rubric_grade(item, extra: dict) -> dict:
    """A hand-written rubric grade: every criterion met, each located by a quote."""
    quotes = extra["grade"]
    output = {
        "verdicts": [
            {
                "criterion_id": c.id,
                "outcome": "met",
                "quote": q,
                "region": None,
                "basis": "quote",
            }
            for c, q in zip(item.private.criteria, quotes, strict=True)
        ],
        "named_error": None,
        "error_severity": None,
        "correction_hint": None,
        "uncertain": False,
    }
    return graded_fields(output, DEMO_MODEL)


def write_lessons(store: StudyStore, course_id: str, now: datetime) -> None:
    paths = store.paths(course_id)
    for concept_id, spec in LESSONS.items():
        inputs = lesson_inputs(store, course_id, concept_id)
        components = []
        for c in spec["components"]:
            item_id = None
            if form := c.get("form"):
                item_id = next(
                    (i for i, it in inputs.candidates.items() if it.form == form), None
                )
                if item_id is None:
                    continue
            components.append(ComponentOut(
                after_section=c["after_section"], type=c["type"], title=c.get("title"),
                prompt=c.get("prompt"), item_id=item_id, reveal=c.get("reveal"),
                expression=c.get("expression"), a=c.get("a"), b=None, c=None,
                steps=[StepOut(title=t, text=x) for t, x in c.get("steps", [])]))  # fmt: skip
        parsed = LessonOut(
            sections=[SectionOut(heading=h, markdown=m) for h, m in spec["sections"]],
            components=components,
            sources=[
                SourceOut(material_digest=e.material_digest, page=e.page)
                for e in inputs.excerpts
            ],
        )
        out = assemble(parsed, inputs)
        meta = {"status": "ready", "generated_at": now.isoformat(), "sources": out["sources"],
                "item_ids": out["item_ids"],
                "item_revisions": {i: inputs.candidates[i].revision for i in out["item_ids"]},
                "knowledge_revision": inputs.revision, "format": LESSON_FORMAT,
                "model": DEMO_MODEL}  # fmt: skip
        atomic_write_text(paths.lesson(concept_id), out["markdown"])
        write_json(paths.lesson_meta(concept_id), meta)


def write_posters(
    store: StudyStore, course_id: str, snapshot: KnowledgeSnapshot, now
) -> None:
    paths = store.paths(course_id)
    for concept_id, output in POSTERS.items():
        _, concept, language, key = _inputs(store, course_id, concept_id)
        excerpts = concept_excerpts(store, course_id, concept, roles=TEACHING)
        guarded = [
            i
            for i in snapshot.items
            if concept_id in i.concept_ids and i.status == "active"
        ]
        call = poster_call(
            concept.title, concept.summary, concept.kind, language, excerpts, guarded
        )
        assert call.validate is not None
        record = {"status": "ready", "key": key, "generation": new_generation(),
                  "sources": sorted({e.material_digest for e in excerpts}),
                  "generated_at": now.isoformat(), "model": DEMO_MODEL,
                  **call.validate(output)}  # fmt: skip
        write_record(paths.poster(concept_id), record, paths.course_root)
