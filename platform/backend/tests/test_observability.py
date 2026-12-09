"""Readiness check (observability).

Covers: OK when both stores reachable; fail-closed (503-driving `all_ok=False`) when a store is down; and the
FAIL-SOFT `telegram` section — a degraded/absent Telegram side is surfaced but never flips `all_ok`.
"""

from typing import cast
import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.infrastructure.observability import check_readiness


def _mem_sessionmaker():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    return engine, async_sessionmaker(engine)


def _tg(status="disabled", *, token=False, connected=False, clients=0, storage="unknown"):
    """A fake telegram_status() snapshot injected via the telegram_probe seam."""
    return lambda: {
        "status": status,
        "token_configured": token,
        "pool_clients": clients,
        "pool_connected": connected,
        "storage_channel": storage,
    }


async def _noop_storage(*, force: bool = False) -> str:
    """No-op storage_probe injected via the storage_probe seam (keeps tests off the real pyrogram client)."""
    return "unknown"


def test_readiness_ok_when_both_stores_reachable():
    async def run():
        e1, sm1 = _mem_sessionmaker()
        e2, sm2 = _mem_sessionmaker()
        ok, deps = await check_readiness(
            db_sessionmaker=sm1, core_sessionmaker=sm2, telegram_probe=_tg(), storage_probe=_noop_storage
        )
        assert ok is True
        assert deps["database"] == "ok"
        assert deps["core_store"] == "ok"
        assert deps["telegram"]["status"] == "disabled"
        await e1.dispose()
        await e2.dispose()

    asyncio.run(run())


def test_readiness_fails_closed_when_core_store_down():
    async def run():
        e1, sm1 = _mem_sessionmaker()

        def broken():
            raise RuntimeError("core store unreachable")

        ok, deps = await check_readiness(
            db_sessionmaker=sm1,
            core_sessionmaker=cast(async_sessionmaker[AsyncSession], broken),  # a factory that raises when called
            telegram_probe=_tg(),
            storage_probe=_noop_storage,
        )
        assert ok is False
        assert deps["database"] == "ok"
        assert deps["core_store"] == "error"
        await e1.dispose()

    asyncio.run(run())


def test_readiness_telegram_absent_is_disabled_but_ready():
    """Boot-without-Telegram: no bot token → telegram 'disabled', yet /readyz stays ready (all_ok True).

    Hermetic: the snapshot + storage probe are injected so the assertion is deterministic regardless of whether
    TELEGRAM_BOT_TOKEN happens to be set in the ambient env."""

    async def run():
        e1, sm1 = _mem_sessionmaker()
        e2, sm2 = _mem_sessionmaker()
        ok, deps = await check_readiness(
            db_sessionmaker=sm1, core_sessionmaker=sm2, telegram_probe=_tg("disabled"), storage_probe=_noop_storage
        )
        assert ok is True
        tg = deps["telegram"]
        assert tg["status"] == "disabled"
        assert tg["token_configured"] is False
        assert tg["pool_connected"] is False
        assert tg["storage_channel"] in {"unknown", "ok", "error"}
        await e1.dispose()
        await e2.dispose()

    asyncio.run(run())


def test_readiness_refreshes_storage_probe_before_snapshot():
    """/readyz re-probes the storage channel (TTL-gated, fail-soft) so the telegram snapshot is not a frozen
    startup value — the probe is awaited exactly once per readiness check."""

    async def run():
        e1, sm1 = _mem_sessionmaker()
        e2, sm2 = _mem_sessionmaker()
        calls = {"n": 0}

        async def spy(*, force: bool = False) -> str:
            calls["n"] += 1
            return "ok"

        ok, _ = await check_readiness(
            db_sessionmaker=sm1, core_sessionmaker=sm2, telegram_probe=_tg(), storage_probe=spy
        )
        assert ok is True
        assert calls["n"] == 1
        await e1.dispose()
        await e2.dispose()

    asyncio.run(run())


def test_readiness_storage_probe_error_is_fail_soft():
    """Even if the storage-channel refresh raises, readiness is unaffected (telegram never drives all_ok/503)."""

    async def run():
        e1, sm1 = _mem_sessionmaker()
        e2, sm2 = _mem_sessionmaker()

        async def boom(*, force: bool = False) -> str:
            raise RuntimeError("probe blew up")

        ok, deps = await check_readiness(
            db_sessionmaker=sm1, core_sessionmaker=sm2, telegram_probe=_tg("disabled"), storage_probe=boom
        )
        assert ok is True
        assert deps["telegram"]["status"] == "disabled"
        await e1.dispose()
        await e2.dispose()

    asyncio.run(run())


def test_readiness_telegram_down_does_not_flip_unready():
    """Token configured but pool disconnected → telegram 'degraded', all_ok still True (fail-soft)."""

    async def run():
        e1, sm1 = _mem_sessionmaker()
        e2, sm2 = _mem_sessionmaker()
        probe = _tg("degraded", token=True, connected=False, clients=1, storage="unknown")
        ok, deps = await check_readiness(
            db_sessionmaker=sm1, core_sessionmaker=sm2, telegram_probe=probe, storage_probe=_noop_storage
        )
        assert ok is True  # Telegram down must NOT fail-close readiness
        assert deps["telegram"]["status"] == "degraded"
        await e1.dispose()
        await e2.dispose()

    asyncio.run(run())


def test_readiness_telegram_snapshot_error_is_fail_soft():
    """Even if the telegram snapshot itself raises, readiness is unaffected and telegram is reported degraded."""

    async def run():
        e1, sm1 = _mem_sessionmaker()
        e2, sm2 = _mem_sessionmaker()

        def boom():
            raise RuntimeError("snapshot blew up")

        ok, deps = await check_readiness(
            db_sessionmaker=sm1, core_sessionmaker=sm2, telegram_probe=boom, storage_probe=_noop_storage
        )
        assert ok is True
        assert deps["telegram"]["status"] == "degraded"
        await e1.dispose()
        await e2.dispose()

    asyncio.run(run())
