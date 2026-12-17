"""Background work must not restart a paid call on every poll."""

import asyncio

import pytest
from fastapi import HTTPException

from lecturepilot.study_api import grade_jobs, lesson_jobs, routes_lessons
from lecturepilot.study_api.store import StudyStore

from study_api_support import FakeStructured, grade_all, seed, use_models, wait_grades
from test_study_lesson_routes import lesson_output, url


@pytest.fixture
def study(client):
    course_id = seed(client)
    fake = FakeStructured({"study.lesson": lesson_output, "study.grade": grade_all()})
    use_models(client, fake)
    return client, course_id, fake


def test_a_rejected_grade_requires_an_explicit_retry(study, monkeypatch):
    client, course_id, fake = study
    base = f"/courses/{course_id}/study/attempts"
    attempt = client.post(base, json={"item_id": "fr-one"}).json()
    path = f"{base}/{attempt['attempt_id']}"
    form = {"idempotency_key": "a1", "markdown": "my answer"}
    assert client.post(path + "/answer", data=form).is_success
    assert client.post(path + "/confidence", json={"confidence": 2}).is_success

    def reject(*args):
        raise HTTPException(409, "event rejected")

    with monkeypatch.context() as patch:
        patch.setattr(grade_jobs, "append_grade", reject)
        assert client.post(path + "/reveal").is_success
        wait_grades(client)
        for _ in range(2):
            assert client.get(path + "/grade").json()["status"] == "failed"
        assert len(fake.calls) == 1
    assert client.post(path + "/regrade").is_success
    wait_grades(client)
    assert client.get(path + "/grade").json()["status"] == "done"
    assert len(fake.calls) == 2
    assert not client.app.state.study.grades.tasks


@pytest.mark.parametrize("step", ["read_status", "is_current"])
def test_lesson_worker_failure_stops_polling(study, monkeypatch, step):
    client, course_id, fake = study

    def unreadable(*args):
        raise OSError("disk error")

    monkeypatch.setattr(lesson_jobs, step, unreadable)
    assert client.get(url(course_id)).status_code == 202
    client.portal.call(client.app.state.study.lessons.wait)
    assert not client.app.state.study.lessons.tasks
    count = len(fake.calls)
    assert client.get(url(course_id)).status_code == 502
    assert client.get(url(course_id)).status_code == 502
    assert len(fake.calls) == count


def test_interrupted_lesson_keeps_the_rewrite_request(study):
    client, course_id, fake = study
    store = StudyStore(client.app.state.layout, "local-owner", "s")
    lesson_jobs.mark_generating(store, course_id, "c-ft", "Explain sampling first")
    assert client.get(url(course_id)).status_code == 202
    client.portal.call(client.app.state.study.lessons.wait)
    assert "Explain sampling first" in fake.calls[0].prompt


def test_lesson_poll_cannot_overwrite_a_concurrent_regeneration(study, monkeypatch):
    client, course_id, fake = study
    store = StudyStore(client.app.state.layout, "local-owner", "s")
    services = client.app.state.study
    body = routes_lessons.RegenerateBody(request="Explain sampling first")
    run = routes_lessons.run_in_threadpool
    overlap = []
    marked = asyncio.Event()
    release = asyncio.Event()

    async def hold_after_mark(fn, *args):
        if fn is routes_lessons._read and not release.is_set():
            overlap.append(fn)
        result = await run(fn, *args)
        if fn is routes_lessons._restart:
            marked.set()
            await release.wait()
        return result

    async def race():
        args = (course_id, "c-ft", store, services)
        start = asyncio.create_task(routes_lessons.regenerate(*args, body))
        await asyncio.wait_for(marked.wait(), 2)
        poll = asyncio.create_task(routes_lessons.lesson(*args))
        await asyncio.sleep(0)
        release.set()
        await asyncio.gather(start, poll)
        await services.lessons.wait()

    monkeypatch.setattr(routes_lessons, "run_in_threadpool", hold_after_mark)
    client.portal.call(race)
    assert not overlap
    calls = [c for c in fake.calls if c.stage == "study.lesson"]
    assert len(calls) == 1 and body.request in calls[0].prompt
    assert client.get(url(course_id)).status_code == 200


def test_regeneration_coalesces_same_request_and_refuses_conflicts(study):
    client, course_id, fake = study
    complete = fake.complete
    release = asyncio.Event()

    async def slow(call):
        await release.wait()
        return await complete(call)

    fake.complete = slow
    path = url(course_id, tail="regenerate")
    body = {"request": "Explain sampling first"}
    try:
        assert client.post(path, json=body).status_code == 202
        assert client.post(path, json=body).status_code == 202
        assert client.post(path, json={"request": "Skip sampling"}).status_code == 409
    finally:
        client.portal.call(release.set)
        client.portal.call(client.app.state.study.lessons.wait)
    assert len([c for c in fake.calls if c.stage == "study.lesson"]) == 1


def test_set_poll_does_not_swallow_an_explicit_retry(study, monkeypatch):
    client, course_id, fake = study
    store = StudyStore(client.app.state.layout, "local-owner", "s")
    jobs = client.app.state.study.grades
    fake.handlers.pop("study.grade")
    base = f"/courses/{course_id}/study/mocks"
    mock = client.post(base, json={"timed": False}).json()
    path = f"{base}/{mock['mock_id']}"
    assert client.put(path + "/answers/fr-one", data={"markdown": "x"}).is_success
    assert client.post(path + "/submit").is_success
    wait_grades(client)
    fake.handlers["study.grade"] = grade_all()
    run = grade_jobs.run_in_threadpool
    prepared = asyncio.Event()
    release = asyncio.Event()

    async def hold_poll(fn, *args, **kwargs):
        result = await run(fn, *args, **kwargs)
        if fn is grade_jobs.prepare and not prepared.is_set():
            prepared.set()
            await release.wait()
        return result

    async def race():
        aid = mock["attempts"]["fr-one"]
        poll = asyncio.create_task(jobs.reconcile(store, course_id, [aid]))
        await asyncio.wait_for(prepared.wait(), 2)
        retry = asyncio.create_task(jobs.regrade(store, course_id, aid))
        await asyncio.sleep(0)
        release.set()
        await asyncio.gather(poll, retry)
        await jobs.wait()

    monkeypatch.setattr(grade_jobs, "run_in_threadpool", hold_poll)
    client.portal.call(race)
    assert len(fake.calls) == 2
