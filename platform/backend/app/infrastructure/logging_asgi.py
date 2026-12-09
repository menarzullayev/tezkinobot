"""Bind a request context to every log line of an HTTP service (decision 0008.76).

ASGI (FastAPI, Starlette):  app.add_middleware(RequestLogContext)
aiohttp services use context_aiohttp.py instead.

request_id comes from the `X-Request-ID` header when it is a short safe token, otherwise a new uuid4;
it is echoed back in the response header. The path is logged without its query string.
"""

import re
import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

import structlog

REQUEST_ID_HEADER = "x-request-id"
_SAFE_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


def request_id_from(header: str | None) -> str:
    if header and _SAFE_ID.fullmatch(header):
        return header
    return uuid.uuid4().hex


class RequestLogContext:
    """Pure ASGI middleware: clean context per HTTP request with request_id, method and path."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        rid = request_id_from(headers.get(REQUEST_ID_HEADER))

        async def send_with_id(message: Message) -> None:
            if message.get("type") == "http.response.start":
                message["headers"] = [*message.get("headers", []), (REQUEST_ID_HEADER.encode(), rid.encode())]
            await send(message)

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=rid, method=scope.get("method"), path=scope.get("path"))
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            structlog.contextvars.clear_contextvars()
