"""/language flow + locale middleware (ADR-019): persist User.language and drive t() from it.

Covers the DB-backed half of the per-user locale feature:
  * `set_user_language` writes the chosen code to `User.language` (and rejects an unsupported code);
  * `resolve_user_locale` reads it back, defaulting to uz for a missing row / unset / removed-locale value;
  * `LocaleMiddleware` resolves the acting user's locale into the contextvar for the handler and resets it after;
  * the `/language` callback updates the DB and confirms in the NEWLY chosen language.

DB harness mirrors test_user_upsert_race: in-memory SQLite + module-global patching of `identity_users.async_session`
and the best-effort core mirror.
"""

import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.modules.identity_auth.infrastructure import users as identity_users
from app.infrastructure.database import Base
from app.infrastructure.models import User
from app.presentation.bot import i18n
from app.presentation.bot import locale as locale_mod
from app.presentation.bot import usersettings as usersettings_mod
from aiogram.types import CallbackQuery, TelegramObject
from aiogram.types import User as TgUser
from app.presentation.bot.middleware import LocaleMiddleware

# --------------------------------------------------------------------------- harness


class _FakeCoreSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        return None


async def _fake_upsert_core_user(core_db, telegram_id, **kwargs):
    return None


def _memory_sessionmaker():
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _create_all(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _patch(monkeypatch, session_maker):
    monkeypatch.setattr(identity_users, "async_session", session_maker)
    monkeypatch.setattr(identity_users, "core_async_session", lambda: _FakeCoreSession())
    monkeypatch.setattr(identity_users, "upsert_core_user", _fake_upsert_core_user)


# --------------------------------------------------------------------------- fake aiogram objects


class _FakeUser:
    def __init__(self, uid):
        self.id = uid
        self.username = None
        self.first_name = None
        self.last_name = None


class _FakeMessage:
    def __init__(self):
        self.edited = None
        self.answered = None

    async def edit_text(self, text, **kwargs):
        self.edited = text

    async def answer(self, text, **kwargs):
        self.answered = text


def _callback(data: str, uid: int) -> CallbackQuery:
    """A real aiogram CallbackQuery (model_construct: the fields the middleware reads, no network)."""
    user = TgUser.model_construct(id=uid, is_bot=False, first_name="t")
    return CallbackQuery.model_construct(id="cb", chat_instance="ci", data=data, from_user=user)


class _FakeCallback:
    def __init__(self, data, uid):
        self.data = data
        self.from_user = _FakeUser(uid)
        self.message = _FakeMessage()
        self.answered = False

    async def answer(self, *args, **kwargs):
        self.answered = True


class _Anon:
    """An event with no acting user (parity with an anonymous update)."""

    from_user = None


# --------------------------------------------------------------------------- set/resolve


async def _set_and_resolve_flow(monkeypatch):
    engine, Session = _memory_sessionmaker()
    await _create_all(engine)
    _patch(monkeypatch, Session)

    await identity_users.get_or_create_user(111)
    # default: language unset → uz
    assert await locale_mod.resolve_user_locale(111) == "uz"

    updated = await locale_mod.set_user_language(111, "ru")
    assert updated is True
    assert await locale_mod.resolve_user_locale(111) == "ru"

    async with Session() as db:
        row = (await db.execute(select(User).where(User.telegram_id == 111))).scalar_one()
        assert row.language == "ru"

    # missing user row → uz (never raises)
    assert await locale_mod.resolve_user_locale(999999) == "uz"

    # a stored value no longer in SUPPORTED_LOCALES (e.g. a removed messages.ftl) → uz
    async with Session() as db:
        db.add(User(telegram_id=222, language="zz"))
        await db.commit()
    assert await locale_mod.resolve_user_locale(222) == "uz"

    await engine.dispose()


def test_set_and_resolve_language(monkeypatch):
    asyncio.run(_set_and_resolve_flow(monkeypatch))


def test_set_user_language_rejects_unsupported(monkeypatch):
    # Validation happens before any DB access, so no session is needed.
    with pytest.raises(ValueError):
        asyncio.run(locale_mod.set_user_language(1, "zz"))


# --------------------------------------------------------------------------- middleware


async def _middleware_flow(monkeypatch):
    engine, Session = _memory_sessionmaker()
    await _create_all(engine)
    _patch(monkeypatch, Session)

    await identity_users.get_or_create_user(333)
    await locale_mod.set_user_language(333, "ru")

    captured = {}

    async def handler(event, data):
        captured["locale"] = i18n.current_locale.get()
        captured["changed"] = i18n.t("settings.language.changed")  # bare t() must be locale-aware
        captured["cancel"] = i18n.t("btn.cancel")  # bare t() → ru translation via the contextvar
        return "ok"

    mw = LocaleMiddleware()
    result = await mw(handler, _callback("noop", 333), {})
    assert result == "ok"
    assert captured["locale"] == "ru"
    assert captured["changed"] == i18n.t("settings.language.changed", locale="ru")  # rendered in ru
    assert captured["cancel"] == i18n.t("btn.cancel", locale="ru")  # ru translation (no uz fallback)
    # contextvar reset after the update
    assert i18n.current_locale.get() == "uz"

    # anonymous event → default uz
    async def anon_handler(event, data):
        captured["anon_locale"] = i18n.current_locale.get()
        return "ok"

    await mw(anon_handler, TelegramObject.model_construct(), {})  # no from_user: anonymous event
    assert captured["anon_locale"] == "uz"

    await engine.dispose()


def test_locale_middleware_sets_and_resets(monkeypatch):
    asyncio.run(_middleware_flow(monkeypatch))


# --------------------------------------------------------------------------- /language callback end-to-end


async def _language_callback_flow(monkeypatch):
    engine, Session = _memory_sessionmaker()
    await _create_all(engine)
    _patch(monkeypatch, Session)

    await identity_users.get_or_create_user(444)
    callback = _FakeCallback("setlang:ru", 444)
    await usersettings_mod.set_language_callback(callback)

    # DB updated to ru
    async with Session() as db:
        row = (await db.execute(select(User).where(User.telegram_id == 444))).scalar_one()
        assert row.language == "ru"
    # confirmation rendered in the NEW language, spinner dismissed
    assert callback.message.edited == i18n.t("settings.language.changed", locale="ru")
    assert callback.answered is True

    # a stale/unsupported code is dismissed without a DB write
    stale = _FakeCallback("setlang:zz", 444)
    await usersettings_mod.set_language_callback(stale)
    assert stale.message.edited is None
    assert stale.answered is True
    async with Session() as db:
        row = (await db.execute(select(User).where(User.telegram_id == 444))).scalar_one()
        assert row.language == "ru"  # unchanged

    await engine.dispose()


def test_language_callback_updates_db_and_confirms(monkeypatch):
    asyncio.run(_language_callback_flow(monkeypatch))
