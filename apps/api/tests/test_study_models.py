from __future__ import annotations

from datetime import date, datetime

import pytest
from pydantic import ValidationError

from lecturepilot.study.events import (
    EVENT_SCHEMA_VERSION,
    AnswerCommitted,
    HelpOpened,
    parse_event_json,
    payload_digest,
)
from lecturepilot.study.knowledge import (
    Course,
    ItemPrivate,
    KnowledgeSnapshot,
    Material,
    McqChoice,
    RubricCriterion,
)
from study_test_helpers import COURSE, T0, concept, item, knowledge


def _mcq_item():
    return item(
        "q-mcq",
        ["a"],
        form="mcq",
        choices=[McqChoice(id="x", text="Option X"), McqChoice(id="y", text="Option Y")],
        private={"mcq_key": "y", "option_explanations": {"x": "SECRET-EXPL-x"}},
    )


def test_public_view_never_contains_private_strings() -> None:
    mcq = _mcq_item()
    dumped = mcq.public_view().model_dump_json()
    for secret in (
        "SECRET-REF",
        "SECRET-WORKED",
        "SECRET-EXPL",
        "criterion k1",
        "mcq_key",
        "worked",
    ):
        assert secret not in dumped
    assert "Stem of q-mcq" in dumped and "Option X" in dumped
    assert "private" not in type(mcq.public_view()).model_fields


def test_public_view_model_rejects_private_fields() -> None:
    view_cls = type(item("q", ["a"]).public_view())
    with pytest.raises(ValidationError):
        view_cls.model_validate({**item("q", ["a"]).public_view().model_dump(), "private": {}})


def test_item_validates_form_specific_private_fields() -> None:
    with pytest.raises(ValidationError):
        item(
            "q",
            ["a"],
            form="mcq",
            choices=[McqChoice(id="x", text="X")],
            private={"mcq_key": "missing"},
        )
    with pytest.raises(ValidationError):
        item("q", ["a"], form="numeric")
    with pytest.raises(ValidationError):
        ItemPrivate(
            criteria=[
                RubricCriterion(id="k", text="t", points=1),
                RubricCriterion(id="k", text="u", points=1),
            ],
            criteria_source="reference",
        )


def test_records_are_strict_and_forbid_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Course(id="c", title="t", language="en", exam_date="2026-12-20")  # strict: no str
    with pytest.raises(ValidationError):
        Course(id="c", title="t", language="en", surprise=True)
    with pytest.raises(ValidationError):
        Course(id="c", title="t", language="en", timezone="Mars/Olympus")
    Course(id="c", title="t", language="de", exam_date=date(2026, 12, 20), timezone="Europe/Berlin")


def test_material_roles_and_page_counts() -> None:
    m = Material(
        path="sheets/s1.pdf",
        digest="d" * 64,
        kind="pdf",
        role="exercise_sheet",
        role_source="model",
        sealed=False,
        page_count=4,
        pages_extracted=4,
        status="ready",
    )
    assert m.role == "exercise_sheet"
    with pytest.raises(ValidationError):
        Material(
            path="x.pdf",
            digest="d",
            kind="pdf",
            role="lecture",
            role_source="model",
            sealed=False,
            page_count=1,
            pages_extracted=1,
            status="ready",
        )
    with pytest.raises(ValidationError):
        Material(
            path="x.pdf",
            digest="d",
            kind="pdf",
            role="slides",
            role_source="model",
            sealed=False,
            page_count=1,
            pages_extracted=2,
            status="ready",
        )


def test_knowledge_rejects_cycles_and_dangling_references() -> None:
    with pytest.raises(ValidationError, match="cycle"):
        knowledge([concept("a", prerequisites=["b"]), concept("b", prerequisites=["a"])], [])
    with pytest.raises(ValidationError, match="unknown concept"):
        knowledge([concept("a")], [item("q", ["zzz"])])
    with pytest.raises(ValidationError, match="duplicate"):
        knowledge([concept("a"), concept("a")], [])
    snap = knowledge(
        [concept("a")], [item("q", ["a"], revision=2)], item_history=[item("q", ["a"], revision=1)]
    )
    assert snap.item_revision("q", 1).revision == 1
    assert snap.item_revision("q", 2).revision == 2
    assert snap.item_revision("q", 3) is None
    assert isinstance(snap, KnowledgeSnapshot)


def _commit(**overrides):
    fields = dict(
        event_id="e1",
        ts=T0,
        course_id=COURSE,
        item_id="q",
        item_revision=1,
        session_id="s",
        attempt_id="a1",
        answer_ref="answers/a1/answer.md",
        could_not_start=False,
        elapsed_s=30,
    )
    fields.update(overrides)
    return AnswerCommitted(**fields)


def test_events_round_trip_through_discriminated_union() -> None:
    event = _commit()
    parsed = parse_event_json(event.model_dump_json())
    assert parsed == event
    assert parsed.schema_version == EVENT_SCHEMA_VERSION
    assert parsed.type == "answer_committed"


def test_events_reject_unknown_schema_versions_and_naive_times() -> None:
    raw = _commit().model_dump(mode="json")
    raw["schema_version"] = 99
    import json

    with pytest.raises(ValidationError):
        parse_event_json(json.dumps(raw))
    with pytest.raises(ValidationError):
        _commit(ts=datetime(2026, 12, 1, 9, 0))


def test_help_before_commit_requires_attempt() -> None:
    with pytest.raises(ValidationError):
        HelpOpened(
            event_id="e",
            ts=T0,
            course_id=COURSE,
            item_id="q",
            item_revision=1,
            session_id="s",
            level="cue",
            before_commit=True,
        )


def test_payload_digest_ignores_event_id_and_timestamp_only() -> None:
    a = _commit()
    b = _commit(event_id="e2", ts=T0.replace(hour=10))
    c = _commit(elapsed_s=31)
    assert payload_digest(a) == payload_digest(b)
    assert payload_digest(a) != payload_digest(c)
