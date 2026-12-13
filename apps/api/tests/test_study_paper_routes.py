"""Paper mocks, the sealed paper, sheet rendering and worksheets."""

from datetime import date, timedelta

import pytest

from lecturepilot.sources.latex_compilation_client import LatexCompilationError
from lecturepilot.study_api import paper_render

from study_api_support import PNG, FakeStructured, grade_all, seed, use_models, wait_grades


@pytest.fixture
def fake_tex(monkeypatch):
    sources = []

    def compile_pdf(*, source, output):
        sources.append(source)
        output.write_bytes(b"%PDF-1.4 fake")
        return output

    monkeypatch.setattr(paper_render, "compile_pdf", compile_pdf)
    return sources


@pytest.fixture
def study(client, fake_tex):
    exam = (date.today() + timedelta(days=30)).isoformat()
    course_id = seed(client, sealed=True, exam_date=exam)
    fake = FakeStructured({"study.grade": grade_all(met=False)})
    use_models(client, fake)
    return client, course_id, fake


def mocks(course_id: str, tail: str = "") -> str:
    return f"/courses/{course_id}/study/mocks" + (f"/{tail}" if tail else "")


def test_timed_paper_mock_starts_explicitly_and_is_graded_by_hand(study, fake_tex):
    client, course_id, _ = study
    mock = client.post(mocks(course_id), json={"delivery": "paper", "timed": True}).json()
    mid = mock["mock_id"]
    assert mock["state"] == "ready" and mock["started_at"] is None and mock["gating"]
    assert "sealed-one" not in mock["attempts"]
    pdf = client.get(mocks(course_id, f"{mid}/pdf"))
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    assert "SECRET" not in fake_tex[-1]
    started = client.post(mocks(course_id, f"{mid}/start")).json()
    assert started["state"] == "open" and started["ends_at"]
    item_id = mock["items"][0]["id"]
    early = client.post(
        mocks(course_id, f"{mid}/items/{item_id}/self-grade"), json={"criteria_met": []}
    )
    assert early.status_code == 409
    finished = client.post(mocks(course_id, f"{mid}/finish"), json={"confidence": {item_id: 2}})
    view = finished.json()
    assert view["state"] == "finished" and not view["gating"]
    assert all(r["reveal"] and r["paper"] for r in view["results"])
    assert view["results"][0]["confidence"] == 2
    graded = client.post(
        mocks(course_id, f"{mid}/items/{item_id}/self-grade"), json={"criteria_met": ["k1"]}
    ).json()
    assert graded["criteria_met"] == ["k1"] and graded["grade"]["verified"] is False
    summary = client.get(mocks(course_id, mid)).json()["summary"]
    assert summary["graded_items"] == 1 and summary["self_graded_score"] == 1
    assert summary["by_concept"] and summary["agreement"][0]["model_criteria"] is None
    # answers without a settled score make the total incomplete, never a false 0
    assert summary["unresolved_items"] == summary["items"] - 1
    assert item_id not in summary["unresolved_item_ids"]
    assert len(summary["unresolved_item_ids"]) == summary["unresolved_items"]


def test_paper_photo_gets_a_model_second_opinion(study):
    client, course_id, fake = study
    mock = client.post(mocks(course_id), json={"delivery": "paper", "timed": False}).json()
    mid = mock["mock_id"]
    item = next(i for i in mock["items"] if i["form"] == "free_response")
    client.post(mocks(course_id, f"{mid}/finish"))
    client.post(mocks(course_id, f"{mid}/items/{item['id']}/self-grade"), json={"criteria_met": []})
    files = [("images[]", ("p.png", PNG, "image/png"))]
    view = client.post(mocks(course_id, f"{mid}/items/{item['id']}/photo"), files=files)
    assert view.status_code == 200, view.text
    wait_grades(client)
    call = next(c for c in fake.calls if c.stage == "study.grade")
    assert call.images and call.images[0][0] == PNG
    summary = client.get(mocks(course_id, mid)).json()["summary"]
    row = next(r for r in summary["agreement"] if r["item_id"] == item["id"])
    assert row["agree"] is True and row["verified"]
    again = client.post(mocks(course_id, f"{mid}/items/{item['id']}/photo"), files=files)
    assert again.status_code == 409


def test_self_model_disagreement_can_be_resolved_directly(study):
    client, course_id, _ = study
    mock = client.post(mocks(course_id), json={"delivery": "paper", "timed": False}).json()
    mid = mock["mock_id"]
    item = next(i for i in mock["items"] if i["form"] == "free_response")
    client.post(mocks(course_id, f"{mid}/finish"))
    body = {"criteria_met": ["k1", "k2"]}
    client.post(mocks(course_id, f"{mid}/items/{item['id']}/self-grade"), json=body)
    files = [("images[]", ("p.png", PNG, "image/png"))]
    attempt = client.post(mocks(course_id, f"{mid}/items/{item['id']}/photo"), files=files).json()
    wait_grades(client)
    url = f"/courses/{course_id}/study/attempts/{attempt['attempt_id']}"
    assert client.get(url).json()["grade"]["disputed"]
    resolved = client.post(url + "/resolve", json={"resolution": "upheld"})
    assert resolved.status_code == 200 and resolved.json()["verified"]


def test_paper_solutions_open_only_after_finishing(study):
    client, course_id, _ = study
    mock = client.post(mocks(course_id), json={"delivery": "paper", "timed": False}).json()
    mid = mock["mock_id"]
    for fmt in ("pdf", "html"):
        early = client.get(mocks(course_id, f"{mid}/solutions/pdf"), params={"format": fmt})
        assert early.status_code == 409 and early.json()["code"] == "finish_required"
    view = client.post(mocks(course_id, f"{mid}/finish")).json()
    assert not any(r["assisted"] for r in view["results"])
    assert client.get(mocks(course_id, f"{mid}/solutions/pdf")).status_code == 200


def test_worksheet_solutions_open_only_after_finishing(study):
    client, course_id, _ = study
    wid = client.post("/study/today/worksheet", json={"course_id": course_id}).json()[
        "worksheet_id"
    ]
    early = client.get(f"/study/worksheets/{wid}/solutions/pdf")
    assert early.status_code == 409 and early.json()["code"] == "finish_required"
    client.post(f"/study/worksheets/{wid}/finish", json={})
    assert client.get(f"/study/worksheets/{wid}/solutions/pdf").status_code == 200


def test_sheet_falls_back_to_html_without_tex(study, monkeypatch):
    client, course_id, _ = study

    def unavailable(*, source, output):
        raise LatexCompilationError("no tex", code="compiler_unavailable")

    monkeypatch.setattr(paper_render, "compile_pdf", unavailable)
    mock = client.post(mocks(course_id), json={"delivery": "paper", "timed": False}).json()
    sheet = client.get(mocks(course_id, f"{mock['mock_id']}/pdf"))
    assert sheet.headers["content-type"].startswith("text/html")
    assert sheet.headers["x-lecturepilot-renderer-reason"] == "tex-unavailable"
    assert "SECRET" not in sheet.text


def test_sealed_paper_needs_confirmation_outside_its_window(study):
    client, course_id, _ = study
    refused = client.post(mocks(course_id), json={"kind": "sealed", "delivery": "paper"})
    assert refused.status_code == 409 and refused.json()["reason"] == "outside_window"
    body = {"kind": "sealed", "delivery": "paper", "timed": False, "outside_window_ok": True}
    sealed = client.post(mocks(course_id), json=body).json()
    assert list(sealed["attempts"]) == ["sealed-one"]
    assert sealed["gating"] and sealed["items"][0]["stem"] == "SECRET sealed stem"
    client.post(mocks(course_id, f"{sealed['mock_id']}/finish"))
    assert client.post(mocks(course_id), json=body).status_code == 409  # written already


def test_worksheet_prints_todays_set_once(study, fake_tex):
    client, course_id, _ = study
    created = client.post("/study/today/worksheet", json={"course_id": course_id})
    assert created.status_code == 201, created.text
    sheet = created.json()
    wid = sheet["worksheet_id"]
    assert sheet["kind"] == "worksheet" and not sheet["gating"] and sheet["attempts"]
    again = client.post("/study/today/worksheet", json={"course_id": course_id})
    assert again.status_code == 200 and again.json()["worksheet_id"] == wid
    listed = client.get("/study/worksheets", params={"status": "open"}).json()["worksheets"]
    assert [w["worksheet_id"] for w in listed] == [wid]
    today = client.get("/study/today").json()
    course = next(c for c in today["courses"] if c["course_id"] == course_id)
    assert course["open_worksheet_id"] == wid
    assert [e.get("worksheet_id") for e in course["entries"] if e["kind"] == "resume"] == [wid]
    item_id, attempt_id = next(iter(sheet["attempts"].items()))
    url = f"/courses/{course_id}/study/attempts/{attempt_id}/reveal"
    assert client.post(url).json()["worksheet_id"] == wid
    assert client.get(f"/study/worksheets/{wid}/pdf").status_code == 200
    finished = client.post(f"/study/worksheets/{wid}/finish", json={}).json()
    assert finished["state"] == "finished" and all(r["reveal"] for r in finished["results"])
    graded = client.post(
        f"/study/worksheets/{wid}/items/{item_id}/self-grade", json={"criteria_met": ["k1"]}
    )
    assert graded.status_code == 200 and graded.json()["self_mark"] == "saved"
    assert client.get("/study/worksheets", params={"status": "open"}).json()["worksheets"] == []
