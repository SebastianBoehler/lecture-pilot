"""Serve only the assets named by the worker's pinned manifest."""

from functools import lru_cache
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response

from lecturepilot.core.downloads import DownloadError, download_verified

MANIFEST = Path("apps/web/src/speech/whistleAssets.json")
MEDIA_TYPES = {".mjs": "application/javascript", ".wasm": "application/wasm"}


def register_speech_routes(app: FastAPI) -> None:
    # Only the four pinned manifest entries can reach this per-app cache.
    cached_asset = lru_cache(maxsize=4)(download_verified)

    @app.get("/speech/{version}/{name}")
    def speech(version: str, name: str) -> Response:
        manifest = json.loads(MANIFEST.read_text())
        asset = next((item for item in manifest["files"] if item["name"] == name), None)
        if version != manifest["directory"] or asset is None:
            raise HTTPException(404)
        try:
            data = cached_asset(name, asset["url"], asset["sha256"])
        except DownloadError as error:
            raise HTTPException(503, str(error)) from error
        return Response(
            data + asset.get("append", "").encode(),
            media_type=MEDIA_TYPES.get(Path(name).suffix, "application/octet-stream"),
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )
