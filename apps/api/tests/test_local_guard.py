import pytest
from fastapi.testclient import TestClient

from lecturepilot.app import create_app


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "null",
        "http://example.org",
        "https://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://localhost:5173",
    ],
)
def test_writes_require_exact_origin(client, course, origin):
    client.headers.pop("Origin")
    headers = {"Origin": origin} if origin else {}
    assert client.get("/health").is_success
    assert client.delete(course, headers=headers).status_code == 403
    response = client.post(
        course + "/materials", headers=headers, files={"files": ("notes.md", b"notes")}
    )
    assert response.status_code == 403
    assert client.get(course + "/materials").json()["files"] == []


def test_rejects_rebinding_and_ambiguous_headers(client, course):
    assert client.get("/health", headers={"Host": "localhost.evil.org"}).status_code == 400
    assert client.get("/health", headers={"Host": "localhost:80@evil.org"}).status_code == 400
    origin = client.headers["Origin"]
    assert (
        client.delete(course, headers=[("Origin", origin), ("Origin", origin)]).status_code == 403
    )
    for site in ("same-site", "cross-site"):
        assert client.delete(course, headers={"Sec-Fetch-Site": site}).status_code == 403
    assert client.delete(course, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 204


def test_remote_client_cannot_spoof_forwarded_ip():
    client = TestClient(create_app(), base_url="http://localhost", client=("10.0.0.1", 123))
    assert client.get("/health", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 403


def test_limit_and_headers(client):
    assert client.get("/health").headers["x-content-type-options"] == "nosniff"
    assert client.post("/courses", headers={"Content-Length": "999999999"}).status_code == 413


def test_reject_legacy_root_before_writing(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_WORKSPACE_ROOT", str(tmp_path))
    legacy = tmp_path / "courses" / "old" / "course"
    legacy.mkdir(parents=True)
    (legacy / "course.json").write_text("{}")
    with pytest.raises(RuntimeError, match="empty workspace"):
        with TestClient(create_app()):
            pytest.fail("Started on legacy data")
    assert list(tmp_path.iterdir()) == [tmp_path / "courses"]


def test_health_and_readiness(client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").status_code == 503
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert client.get("/ready").status_code == 200
    monkeypatch.setenv("LECTUREPILOT_DOCUMENT_CONVERTER_URL", "http://127.0.0.1:1")
    assert client.get("/ready").status_code == 503


def test_chunked_body_over_limit_gets_413(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("LECTUREPILOT_MAX_REQUEST_BYTES", "8")
    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 123)) as client:
        response = client.post(
            "/courses",
            content=iter([b'{"title":', b'"hello"}']),
            headers={"Origin": "http://localhost", "Content-Type": "application/json"},
        )
        assert response.status_code == 413


def test_allowed_hosts_are_checked_during_app_creation(monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_ALLOWED_HOSTS", "localhost,example.org")
    with pytest.raises(RuntimeError, match="allowed hosts"):
        create_app()


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS", "POST", "PUT", "DELETE", "PATCH"])
@pytest.mark.parametrize("site", ["same-site", "cross-site"])
def test_fetch_metadata_blocks_all_methods(client, method, site):
    assert client.request(method, "/health", headers={"Sec-Fetch-Site": site}).status_code == 403


def test_read_navigation_and_ambiguous_fetch_metadata(client):
    assert client.get("/health", headers={"Sec-Fetch-Site": "none"}).is_success
    headers = [("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "cross-site")]
    assert client.get("/health", headers=headers).status_code == 403


def test_websocket_requires_local_peer_host_and_exact_http_origin(client):
    from starlette.routing import WebSocketRoute
    from starlette.websockets import WebSocket, WebSocketDisconnect

    async def ws(socket: WebSocket):
        await socket.accept()
        await socket.close()

    # Exercise the ASGI guard without FastAPI's HTTP-only usage dependency.
    client.app.router.routes.append(WebSocketRoute("/ws", ws))
    url = "ws://127.0.0.1:5173/ws"
    with client.websocket_connect(url, headers={"Sec-Fetch-Site": "same-origin"}):
        pass
    for headers in [
        {"Host": "other"},
        {"Origin": "http://127.0.0.1:5174"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ]:
        with (
            pytest.raises(WebSocketDisconnect) as error,
            client.websocket_connect(url, headers=headers),
        ):
            pytest.fail("Unsafe WebSocket accepted")
        assert error.value.code == 1008
    client.headers.pop("Origin")
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(url):
        pytest.fail("Missing Origin accepted")
    remote = TestClient(client.app, client=("10.0.0.2", 123))
    with (
        pytest.raises(WebSocketDisconnect),
        remote.websocket_connect(url, headers={"Origin": "http://127.0.0.1:5173"}),
    ):
        pytest.fail("Remote WebSocket accepted")
