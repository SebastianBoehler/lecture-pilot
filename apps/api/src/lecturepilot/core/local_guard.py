"""Restrict the API to loopback clients and same-origin browser writes."""

import os
import re
from ipaddress import ip_address

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_LOCAL_HOSTS = {"localhost", "127.0.0.1"}


def allowed_hosts() -> set[str]:
    hosts = os.getenv("LECTUREPILOT_ALLOWED_HOSTS", "localhost,127.0.0.1")
    allowed = {host.strip() for host in hosts.split(",")}
    if not allowed <= _LOCAL_HOSTS:
        raise RuntimeError("Only localhost and 127.0.0.1 are allowed hosts.")
    return allowed


class LocalGuard:
    def __init__(self, app: ASGIApp, allowed: set[str] | None = None) -> None:
        self.app = app
        self.allowed = allowed_hosts() if allowed is None else allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"}:
            error = self.reject(scope)
            if error:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                code, detail = error
                await JSONResponse({"detail": detail}, status_code=code)(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def reject(self, scope: Scope) -> tuple[int, str] | None:
        client = scope.get("client")
        try:
            local = client and ip_address(client[0]).is_loopback
        except ValueError:
            local = False
        if not local:
            return 403, "Only loopback connections are allowed."
        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        if len(hosts) != 1:
            return 400, "Expected one Host header."
        host = hosts[0].lower()
        name, sep, port = host.partition(":")
        if name not in self.allowed or (
            sep and not (re.fullmatch("[0-9]{1,5}", port) and 0 < int(port) <= 65535)
        ):
            return 400, "Invalid local Host."
        read = scope["type"] == "http" and scope["method"] in {"GET", "HEAD", "OPTIONS"}
        sites = headers.getlist("sec-fetch-site")
        if sites and sites != ["same-origin"] and not (read and sites == ["none"]):
            return 403, "Cross-origin requests are not allowed."
        if not read:
            scheme = {"ws": "http", "wss": "https"}.get(scope["scheme"], scope["scheme"])
            if headers.getlist("origin") != [f"{scheme}://{host}"]:
                return 403, "Writes and WebSockets require the exact local Origin."
        return None
