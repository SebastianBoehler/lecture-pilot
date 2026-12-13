import pytest
from fastapi.testclient import TestClient

from lecturepilot.serve import create_server, main


def test_spa_and_api_share_origin_but_not_fallback_or_csp(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_WORKSPACE_ROOT", str(tmp_path / "workspace"))
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("Home")
    (dist / "main.js").write_text("app()")
    origin = "http://127.0.0.1:5173"
    with TestClient(create_server(dist), base_url=origin, client=("127.0.0.1", 123)) as client:
        for path in ("/", "/courses/example/lesson"):
            page = client.get(path)
            assert page.text == "Home"
            assert "script-src 'self'" in page.headers["content-security-policy"]
        assert client.get("/main.js").text == "app()"
        for path in ("/api", "/api/missing", "/missing.js", "/assets/missing"):
            assert client.get(path).status_code == 404
        assert client.get("/", headers={"host": "example.org"}).status_code == 400
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.post("/api/courses").status_code == 403
        created = client.post(
            "/api/courses", headers={"origin": origin}, json={"title": "Stats", "language": "en"}
        )
        assert created.is_success, created.text
        assert client.get("/api/courses").json() == [created.json()]


def test_missing_key_exits_before_browser(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["lecturepilot", "serve"])
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        main()
    assert "OPENAI_API_KEY" in capsys.readouterr().err


async def test_browser_opens_only_after_successful_bind(monkeypatch):
    from lecturepilot.serve import BrowserServer
    import uvicorn

    calls = []

    async def startup(server, sockets):
        server.started = bool(sockets)

    monkeypatch.setattr(uvicorn.Server, "startup", startup)
    monkeypatch.setattr("webbrowser.open", calls.append)
    server = BrowserServer(uvicorn.Config("unused", port=15173))
    await server.startup()
    assert not calls
    await server.startup([object()])
    assert calls == ["http://127.0.0.1:15173/"]
