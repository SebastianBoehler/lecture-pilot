"""Loopback-only entry point for the built web app and its API."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import webbrowser

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles
import uvicorn

from lecturepilot.app import create_app
from lecturepilot.core.local_guard import LocalGuard
from lecturepilot.core.security_headers import SecurityHeadersMiddleware
from lecturepilot.llm.providers import ProviderConfigurationError, ProviderRegistry

WEB_CSP = (
    "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
    "form-action 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; "
    "style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data: blob:; "
    "media-src 'self' blob:; connect-src 'self'"
)


class WebFiles(StaticFiles):
    async def get_response(self, path, scope):
        if path == "api" or path.startswith(("api/", "../")):
            raise HTTPException(404)
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or Path(path).suffix or path.startswith("assets/"):
                raise
            response = await super().get_response("index.html", scope)
        response.headers["Content-Security-Policy"] = WEB_CSP
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
        return response


def create_server(dist: Path) -> FastAPI:
    api = create_app()

    @asynccontextmanager
    async def lifespan(app):
        async with api.router.lifespan_context(api):
            yield

    server = FastAPI(lifespan=lifespan, openapi_url=None)
    server.add_middleware(LocalGuard)
    server.add_middleware(SecurityHeadersMiddleware)
    server.mount("/api", api)
    server.mount("/", WebFiles(directory=dist))
    return server


class BrowserServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            url = f"http://127.0.0.1:{self.config.port}/"
            await asyncio.to_thread(webbrowser.open, url)


def main() -> None:
    parser = argparse.ArgumentParser(prog="lecturepilot")
    parser.add_argument("command", choices=["serve"])
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=5173)
    args = parser.parse_args()
    try:
        ProviderRegistry.from_env().require_ready([])
    except ProviderConfigurationError as exc:
        parser.error(f"{exc} Set it in .env.local.")
    dist = Path("apps/web/dist")
    if not (dist / "index.html").is_file():
        parser.error("Run npm run build from the repository root first.")
    config = uvicorn.Config(
        create_server(dist),
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,
        access_log=False,
        server_header=False,
    )
    server = (uvicorn.Server if args.no_browser else BrowserServer)(config)
    try:
        server.run()
    except KeyboardInterrupt:
        return
    if not server.started:
        raise SystemExit(1)
