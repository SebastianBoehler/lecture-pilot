"""Source pages point at the answer, so an attempt shows them only after the reveal."""

from datetime import date, timedelta

import pytest

from study_api_support import FakeStructured, grade_all, seed, use_models
from test_study_attempt_routes import answer, reveal, start, url


@pytest.fixture
def study(client):
    course_id = seed(client, exam_date=(date.today() + timedelta(days=30)).isoformat())
    use_models(client, FakeStructured({"study.grade": grade_all(met=True)}))
    return client, course_id


def test_sources_stay_hidden_until_the_reveal(study):
    client, course_id = study
    issued = start(client, course_id, "fr-one")
    assert issued["item"]["anchors"] == []
    aid = issued["attempt_id"]
    assert answer(client, course_id, aid, markdown="x").status_code == 200
    assert client.get(url(course_id, aid)).json()["item"]["anchors"] == []
    revealed = reveal(client, course_id, aid)
    assert revealed.status_code == 200, revealed.text
    assert revealed.json()["item"]["anchors"], "sources return after the reveal"
