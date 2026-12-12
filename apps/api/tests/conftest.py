import os
import pytest
from fastapi.testclient import TestClient

os.environ["LECTUREPILOT_ENV"] = "test"


@pytest.fixture(autouse=True)
def isolate_env(monkeypatch):
    for name in tuple(os.environ):
        if name.startswith("LECTUREPILOT_") and name != "LECTUREPILOT_ENV":
            monkeypatch.delenv(name)


@pytest.fixture
def client(tmp_path, monkeypatch):
    from lecturepilot.app import create_app

    monkeypatch.setenv("LECTUREPILOT_WORKSPACE_ROOT", str(tmp_path))
    base = "http://127.0.0.1:5173"
    with TestClient(
        create_app(), base_url=base, headers={"Origin": base}, client=("127.0.0.1", 12345)
    ) as test_client:
        yield test_client


@pytest.fixture
def course(client):
    response = client.post("/courses", json={"title": "Statistics", "language": "en"})
    assert response.is_success, response.text
    return "/courses/" + response.json()["id"]
