"""Ops endpoints (/health, /ready, /metrics) on 127.0.0.1 and their own port, outside the public app port.

The socket is bound here, not by uvicorn: a busy port is logged and the process goes on (uvicorn would exit).
The ops server's uvicorn config leaves logging alone (log_config=None, no access log), so it cannot reconfigure the
application's logs. Port 0 turns the ops server off.
"""

import asyncio
import logging
import socket
from typing import Any

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response

from app.infrastructure.observability import check_readiness, metrics_response

logger = logging.getLogger("tezkino.ops")

OPS_HOST = "127.0.0.1"


def build_ops_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    async def health() -> dict[str, str]:
        """Liveness: the process answers."""
        return {"status": "ok"}

    @app.get("/ready", response_model=None)
    async def ready() -> JSONResponse | dict[str, Any]:
        """Readiness: the platform database and the core store answer. 503 when either does not."""
        ok, deps = await check_readiness()
        if not ok:
            return JSONResponse(status_code=503, content={"status": "unready", "dependencies": deps})
        return {"status": "ready", "dependencies": deps}

    @app.get("/metrics")
    async def metrics() -> Response:
        return metrics_response()

    return app


def bind_ops_socket(port: int) -> socket.socket | None:
    """Bind 127.0.0.1:port. A port that is in use is logged and returns None; nothing is raised."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((OPS_HOST, port))
        sock.listen(16)
    except OSError as exc:
        logger.error("ops port %s on %s is unavailable; ops endpoints are off: %s", port, OPS_HOST, exc)
        sock.close()
        return None
    return sock


def make_ops_server() -> uvicorn.Server:
    """A uvicorn server for the ops app; its logging, access log and lifespan are left alone."""
    config = uvicorn.Config(build_ops_app(), log_config=None, access_log=False, lifespan="off")
    return uvicorn.Server(config)


async def serve_ops(sock: socket.socket) -> None:
    await make_ops_server().serve(sockets=[sock])


def start_ops_server(port: int) -> asyncio.Task[None] | None:
    """Start the ops server as a task of the running loop. Returns None when it is off or the port is busy."""
    if port <= 0:
        return None
    sock = bind_ops_socket(port)
    if sock is None:
        return None
    logger.info("ops endpoints on http://%s:%s (/health, /ready, /metrics)", OPS_HOST, sock.getsockname()[1])
    return asyncio.create_task(serve_ops(sock), name="ops-server")
