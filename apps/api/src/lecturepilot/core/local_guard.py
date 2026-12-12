"""Restrict the API to loopback clients and same-origin browser writes."""

import os
import re
from ipaddress import ip_address

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_LOCAL_HOSTS = {"localhost", "127.0.0.1"}


class LocalGuard:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        hosts = os.getenv("LECTUREPILOT_ALLOWED_HOSTS", "localhost,127.0.0.1")
        self.allowed = {host.strip() for host in hosts.split(",")}
        if not self.allowed <= _LOCAL_HOSTS:
            raise RuntimeError("Only localhost and 127.0.0.1 are allowed hosts.")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            error = self.reject(scope)
            if error:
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
        if scope["method"] not in {"GET", "HEAD", "OPTIONS"}:
            origin = f"{scope['scheme']}://{host}"
            if headers.getlist("origin") != [origin] or headers.getlist("sec-fetch-site") not in (
                [],
                ["same-origin"],
            ):
                return 403, "Writes require the exact local Origin."
        return None
