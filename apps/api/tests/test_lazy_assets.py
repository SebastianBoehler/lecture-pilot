from hashlib import sha256
import json

import httpx
import pytest

from lecturepilot.core.downloads import DownloadError, pinned_bytes


def test_speech_downloads_only_requested_pinned_asset(client, tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "directory": "v1",
                "files": [
                    {
                        "name": "needle.mjs",
                        "url": "https://test/needle",
                        "sha256": sha256(b"source").hexdigest(),
                        "append": " export default needle;",
                    }
                ],
            }
        )
    )
    monkeypatch.setattr("lecturepilot.core.speech.MANIFEST", manifest)
    before = set(tmp_path.rglob("*"))
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, content=b"source")

    with httpx.Client(transport=httpx.MockTransport(respond)) as network:
        monkeypatch.setattr(httpx, "stream", lambda method, url, **kw: network.stream(method, url))
        assert client.get("/speech/v1/missing").status_code == 404
        assert client.get("/speech/other/needle.mjs").status_code == 404
        assert not calls
        for _ in range(2):
            result = client.get("/speech/v1/needle.mjs")
            assert result.text == "source export default needle;"
            assert result.headers["content-type"] == "application/javascript"
        assert len(calls) == 1
        assert set(tmp_path.rglob("*")) == before


def test_wrong_digest_on_disk_is_rejected(tmp_path):
    path = tmp_path / "asset"
    path.write_bytes(b"edited")
    with pytest.raises(DownloadError, match="checksum"):
        pinned_bytes(path, "https://test/asset", "0" * 64)
