"""Ops endpoints on 127.0.0.1 and their own port: the busy port is logged and the process goes on.

Covered: a busy port returns no server and logs an error (nothing raised); port 0 turns the ops server off; the socket
binds the loopback address only; /health, /ready and /metrics answer through the ASGI app (readiness mocked); a real
socket serves the same app and stops when its task is cancelled.
"""

import asyncio
import logging
import socket
from typing import Any

import httpx
import pytest

from app.infrastructure import ops_server


def _occupied_port() -> tuple[socket.socket, int]:
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    return blocker, blocker.getsockname()[1]


def test_busy_port_is_logged_and_no_server_starts(caplog: pytest.LogCaptureFixture) -> None:
    blocker, port = _occupied_port()
    try:
        with caplog.at_level(logging.ERROR, logger="tezkino.ops"):
            assert ops_server.bind_ops_socket(port) is None
        assert any("unavailable" in record.getMessage() for record in caplog.records)
    finally:
        blocker.close()


def test_port_zero_turns_the_ops_server_off() -> None:
    async def _go() -> None:
        assert ops_server.start_ops_server(0) is None

    asyncio.run(_go())


def test_busy_port_does_not_stop_start_ops_server() -> None:
    blocker, port = _occupied_port()

    async def _go() -> None:
        assert ops_server.start_ops_server(port) is None

    try:
        asyncio.run(_go())
    finally:
        blocker.close()


def test_socket_binds_loopback_only() -> None:
    sock = ops_server.bind_ops_socket(0)
    assert sock is not None
    try:
        assert sock.getsockname()[0] == "127.0.0.1"
    finally:
        sock.close()


def test_endpoints_answer_through_the_asgi_app(monkeypatch: pytest.MonkeyPatch) -> None:
    state: dict[str, Any] = {"ok": True}

    async def fake_check() -> tuple[bool, dict[str, Any]]:
        return bool(state["ok"]), {"platform_db": "up" if state["ok"] else "down"}

    monkeypatch.setattr(ops_server, "check_readiness", fake_check)
    transport = httpx.ASGITransport(app=ops_server.build_ops_app())

    async def _go() -> None:
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            health = await client.get("/health")
            assert health.status_code == 200
            assert health.json() == {"status": "ok"}

            ready = await client.get("/ready")
            assert ready.status_code == 200
            assert ready.json()["status"] == "ready"

            state["ok"] = False
            unready = await client.get("/ready")
            assert unready.status_code == 503
            assert unready.json()["status"] == "unready"

            metrics = await client.get("/metrics")
            assert metrics.status_code == 200

            assert (await client.get("/docs")).status_code == 404

    asyncio.run(_go())


def test_real_socket_serves_and_stops_on_request(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_check() -> tuple[bool, dict[str, Any]]:
        return True, {}

    monkeypatch.setattr(ops_server, "check_readiness", fake_check)

    async def _go() -> None:
        sock = ops_server.bind_ops_socket(0)
        assert sock is not None
        port = sock.getsockname()[1]
        server = ops_server.make_ops_server()
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=5) as client:
                response = None
                for _ in range(100):
                    try:
                        response = await client.get("/health")
                        break
                    except httpx.TransportError:
                        await asyncio.sleep(0.05)
                assert response is not None and response.status_code == 200
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=10)
            sock.close()

    asyncio.run(_go())
