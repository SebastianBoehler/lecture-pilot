"""Open one level of help on an attempt and persist the served text.

Before commit: prompt, cue, sibling worked example or worked step (a safe first step of this
item, refused when none exists); the attempt becomes assisted. Refused under exam conditions and in mocks and worksheets.
After commit: sibling worked example or a worked step on a sibling; they never change the
committed evidence. The `help_opened` event is appended before the text is returned.
"""

from __future__ import annotations

import hashlib

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool

from lecturepilot.study.events import HelpOpened
from lecturepilot.study.items import Item
from lecturepilot.study_api.attempt_meta import ServedHelp, update_meta
from lecturepilot.study_api.attempt_models import HelpView
from lecturepilot.study_api.attempt_views import load, self_mark_state
from lecturepilot.study_api.help_content import (
    choose_sibling,
    first_step,
    hint_call,
    safe_first_step,
    worked_example_markdown,
)
from lecturepilot.study_api.attempts import require_confidence
from lecturepilot.study_api.learner_brief import hint_brief
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.model_seam import StudyModels
from lecturepilot.study_api.store import StudyStore, now, read_json, write_json

PRE_COMMIT = ("prompt", "cue", "sibling_worked_example", "worked_step")
POST_COMMIT = ("sibling_worked_example", "worked_step")
NO_HELP_MODES = frozenset({"mock", "sealed_mock", "worksheet"})


def _plan(store: StudyStore, course_id: str, attempt_id: str, level: str):
    data = load(store, course_id)
    record = data.record(attempt_id)
    item = data.item_of(record)
    before = record.committed_at is None
    if before:
        if level not in PRE_COMMIT:
            raise HTTPException(422, f"Unknown help level {level}.")
        if record.mode in NO_HELP_MODES:
            raise HTTPException(409, "Help is not available under exam conditions.")
        require_no_exam_conditions(store, course_id, "Help")
    elif level not in POST_COMMIT:
        raise HTTPException(409, "After the commit, help is a worked example or a worked step.")
    else:
        require_confidence(record)
    served = [h for h in data.state.help if h.attempt_id == attempt_id]
    sibling = None
    if level == "sibling_worked_example" or (level == "worked_step" and not before):
        sibling = choose_sibling(data, item, _missed(data, record, item))
        if sibling is None:
            raise HTTPException(404, "No similar worked problem is available for this item.")
    elif level == "worked_step" and safe_first_step(item) is None:
        raise HTTPException(404, "There is no first step to show without giving the answer away.")
    return item, before, sibling, served


def _missed(data, record, item: Item) -> frozenset[str]:
    """Skills to demonstrate: the item's concepts' weak facets, and after a released grade the
    facets of this attempt's criteria that were not met."""
    weak = set(data.state.weak_facets(item.concept_ids))
    if record.revealed and record.verified and self_mark_state(record) != "pending":
        facet = {c.id: c.facet for c in item.private.criteria}
        weak |= {
            f
            for cid, outcome in record.criterion_outcomes.items()
            if outcome != "met" and (f := facet.get(cid))
        }
    return frozenset(weak)


def _hint_inputs(store: StudyStore, course_id: str, item: Item) -> tuple:
    learner = hint_brief(store, course_id, item)
    variant = hashlib.sha256(learner.encode()).hexdigest()[:16] if learner else ""
    snapshot = store.require_snapshot(course_id)
    summaries = tuple(
        topic.summary.strip()
        for cid in item.concept_ids
        if (topic := snapshot.concept(cid)) and topic.summary.strip()
    )
    call = hint_call(item, learner, summaries)
    return call, store.paths(course_id).hint_cache(item.id, item.revision, variant)


async def _hints(store: StudyStore, models: StudyModels, course_id: str, item: Item) -> dict:
    """Prompt and cue, cached per item revision and learner context (notes, shaky
    prerequisites, failed skills): a changed context writes new hints."""
    call, path = await run_in_threadpool(_hint_inputs, store, course_id, item)
    context_key = hashlib.sha256("\0".join(call.texts()).encode()).hexdigest()
    cached = await run_in_threadpool(read_json, path)
    if isinstance(cached, dict) and cached.get("context_key") == context_key:
        if {"prompt", "cue"} <= cached.keys():
            return {level: cached[level] for level in ("prompt", "cue")}
    reply = await models.structured.complete(call)
    await run_in_threadpool(write_json, path, {"context_key": context_key, **reply.output})
    return reply.output


async def open_help(
    store: StudyStore, models: StudyModels, course_id: str, attempt_id: str, level: str
) -> HelpView:
    item, before, sibling, _ = await run_in_threadpool(_plan, store, course_id, attempt_id, level)
    if level in ("prompt", "cue"):
        content = (await _hints(store, models, course_id, item))[level]
    elif level == "sibling_worked_example":
        content = worked_example_markdown(sibling, "Worked example (a similar problem)")
    elif sibling is not None:
        content = (
            f"**A worked step on a similar problem**\n\n{sibling.stem}\n\n{first_step(sibling)}"
        )
    else:
        content = f"**First step**\n\n{safe_first_step(item)}"
    return await run_in_threadpool(
        _record, store, course_id, attempt_id, level, before, content, sibling
    )


def _record(store, course_id, attempt_id, level, before, content, sibling) -> HelpView:
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        if (record.committed_at is None) != before:
            raise HTTPException(409, "The attempt changed; open the help again.")
        item = data.item_of(record)
        event = store.event(
            HelpOpened,
            course_id,
            item,
            level=level,
            before_commit=before,
            attempt_id=attempt_id,
            source_item_id=sibling.id if sibling is not None else None,
        )
        store.append(course_id, event)
        served = ServedHelp(
            level=level,
            content_markdown=content,
            source_item_id=sibling.id if sibling is not None else None,
            before_commit=before,
            at=now().isoformat(),
        )
        update_meta(data.paths, attempt_id, lambda m: m.help.append(served))
        return HelpView(**served.model_dump())
