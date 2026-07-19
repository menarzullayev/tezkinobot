"""Admin /getme — the ``metrics`` section (features #9–#13): funnel · revenue · queue · catalog · complaints.

Covers, against an in-memory SQLite PLATFORM store (the section's probes are cheap COUNT/aggregate reads) + the
console fakes (no live bot):

* each of the five probes renders its real figures off seeded rows (#9 funnel, #10 revenue+grants, #11 queue,
  #12 catalog mix, #13 complaints), incl. the ⚠️ complaints signal + the failed-queue ⚠️ headline;
* GRACEFUL DEGRADATION — a probe whose table is missing / errors renders its "unavailable" line and NEVER blanks or
  crashes the panel (the whole section still renders, other probes unaffected);
* the section navigates end-to-end through the shell (``getme:nav:metrics`` edits in place, balanced send-HTML,
  ⬅️ back row appended, fail-closed on a non-admin).
"""

import asyncio
import gettext as _gettext
import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (
    Complaint,
    EntitlementGrant,
    LoginCode,
    NotificationJob,
    PublicTitle,
    Transaction,
    User,
)
from app.promo import PromoCode, PromoRedemption
from app.tgbot.admin import panel
from app.tgbot.admin.panel import _CB_NAV_HOME, _CB_NAV_PREFIX, getme_navigate
from app.tgbot.admin.sections import metrics as metrics_section
from app.tgbot.markup import md_to_html
from app.time_utils import utcnow

# Reuse the console's fakes (real Message subclass callback, recording bot) so the nav path matches production.
from test_admincmd import _FakeBot, _FakeCallback  # noqa: E402
from app.tgbot import i18n

# The section's i18n keys live in its ``_i18n/metrics.json`` (uz/ru/en/kk) until the integrate phase merges them
# into the `.po`. Load them and INSTALL them into the live i18n catalogs for the test run — mirroring what the
# `.po` merge does — so ``t("getme.metrics.*")`` resolves (an unregistered key would otherwise raise KeyError, the
# dev fail-loud). We install the `en` strings and pin the locale to `en` in render tests to assert English text.
_I18N_JSON = Path(__file__).parent.parent / "app/tgbot/admin/sections/_i18n/metrics.json"


class _DictCatalog(_gettext.NullTranslations):
    """A NullTranslations that returns an injected msgid→msgstr map (echoing the msgid for an unknown key)."""

    def __init__(self, mapping: dict[str, str]):
        super().__init__()
        self._mapping = mapping

    def gettext(self, message: str) -> str:  # type: ignore[override]
        return self._mapping.get(message, message)


@pytest.fixture(autouse=True)
def _install_metrics_i18n():
    """Register the section's keys in the live i18n table for the test, then restore. Touches no `.po`."""
    keys = json.loads(_I18N_JSON.read_text(encoding="utf-8"))
    saved_translations = dict(i18n._TRANSLATIONS)
    saved_reference = i18n._REFERENCE_KEYS
    installed: dict[str, dict[str, str]] = {}
    for msgid, per_locale in keys.items():
        for loc, msgstr in per_locale.items():
            installed.setdefault(loc, {})[msgid] = msgstr
    merged: dict[str, _gettext.NullTranslations] = {}
    for loc, base in saved_translations.items():
        overlay = installed.get(loc, {})

        def _chained(message, _base=base, _overlay=overlay):
            hit = _overlay.get(message)
            return hit if hit is not None else _base.gettext(message)

        cat = _DictCatalog(installed.get(loc, {}))
        cat.gettext = _chained  # type: ignore[method-assign]
        merged[loc] = cat
    i18n._TRANSLATIONS = merged
    i18n._REFERENCE_KEYS = saved_reference | frozenset(keys)
    try:
        yield
    finally:
        i18n._TRANSLATIONS = saved_translations
        i18n._REFERENCE_KEYS = saved_reference


_BALANCE_TAGS = "b|i|code|blockquote|tg-emoji"


def _assert_balanced(html: str) -> None:
    import re

    stack: list[str] = []
    for m in re.finditer(rf"</?({_BALANCE_TAGS})(?:\s[^>]*)?>", html):
        tag = m.group(1)
        if m.group(0).startswith("</"):
            assert stack and stack[-1] == tag, f"unbalanced </{tag}> in {html!r}"
            stack.pop()
        else:
            stack.append(tag)
    assert not stack, f"unclosed {stack} in {html!r}"


async def _make_store(seed=True):
    """A fresh in-memory SQLite platform store with the metrics tables, optionally seeded with representative rows."""
    engine = create_async_engine("sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    if seed:
        now = utcnow()
        recent = now - timedelta(hours=1)
        old = now - timedelta(days=3)
        async with Session() as db:
            # #9 funnel: one new+active user (recent), one stale user (old, not active in window).
            db.add(User(telegram_id=1, created_at=recent, last_active=recent))
            db.add(User(telegram_id=2, created_at=old, last_active=old))
            promo = PromoCode(code="REEL1", content_id=10)
            db.add(promo)
            await db.flush()
            db.add(PromoRedemption(promo_code_id=promo.id, user_ref=1, redeemed_at=recent))
            db.add(LoginCode(code="AB12CD", telegram_id=1, expires_at=now + timedelta(minutes=5), created_at=recent))
            # #10 revenue: a paid film (500) + a paid premium (1000) + a pending (ignored) + two active grants.
            db.add(
                Transaction(
                    user_ref=1,
                    provider="stars",
                    provider_ref="p1",
                    amount_minor=500,
                    currency="XTR",
                    content_id=10,
                    scope="film",
                    status="paid",
                )
            )
            db.add(
                Transaction(
                    user_ref=1,
                    provider="stars",
                    provider_ref="p2",
                    amount_minor=1000,
                    currency="XTR",
                    scope="premium",
                    status="paid",
                )
            )
            db.add(
                Transaction(
                    user_ref=2,
                    provider="stars",
                    provider_ref="p3",
                    amount_minor=999,
                    currency="XTR",
                    scope="film",
                    status="pending",
                )
            )
            await db.flush()
            db.add(EntitlementGrant(user_ref=1, scope="film", content_id=10, source_transaction_id=1))
            db.add(
                EntitlementGrant(
                    user_ref=1, scope="premium", source_transaction_id=2, expires_at=now + timedelta(days=30)
                )
            )
            # #11 queue: pending + done + a failed with an error.
            db.add(NotificationJob(kind="broadcast", status="pending"))
            db.add(NotificationJob(kind="reminders", status="done"))
            db.add(NotificationJob(kind="new_content", status="failed", error="boom: chat not found"))
            # #12 catalog: 2 telegram active, 1 proxy active, 1 telegram taken-down; one gated.
            db.add(PublicTitle(tezkino_id="tg-1", source_type="telegram", is_active=True, access_policy="free_public"))
            db.add(PublicTitle(tezkino_id="tg-2", source_type="telegram", is_active=True, access_policy="gated"))
            db.add(PublicTitle(tezkino_id="px-1", source_type="proxy", is_active=True, access_policy="free_public"))
            db.add(PublicTitle(tezkino_id="tg-3", source_type="telegram", is_active=False, access_policy="free_public"))
            # #13 complaints: one open (old), one dismissed.
            db.add(Complaint(numeric_id=10, reason="copyright", status="open", created_at=now - timedelta(hours=10)))
            db.add(Complaint(numeric_id=11, reason="spam", status="dismissed"))
            await db.commit()
    return engine, Session


def _bind(monkeypatch, session_factory):
    monkeypatch.setattr(metrics_section, "_sessionmaker", session_factory)


async def _render_en(ctx=None):
    """Render the metrics body with the active locale pinned to ``en`` (so English assertions match)."""
    token = i18n.set_locale("en")
    try:
        return await metrics_section.render(ctx or SimpleNamespace(signals={}))
    finally:
        i18n.reset_locale(token)


# ─────────────────────────────── probe render (seeded) ───────────────────────────────


def test_metrics_render_seeded(monkeypatch):
    async def _run():
        engine, Session = await _make_store(seed=True)
        _bind(monkeypatch, Session)
        body = await _render_en()
        await engine.dispose()
        return body

    body = asyncio.run(_run())
    html = md_to_html(body)
    _assert_balanced(html)

    # #9 funnel: 1 new, 1 active (in window), 1 promo, 1 login-code claim.
    assert "1 new" in html and "1 active" in html and "1 promo" in html and "1 code" in html
    # #10 revenue: 1500 minor total across 2 paid (pending excluded), 2 active grants; split in the blockquote.
    assert "1500" in html and "2 paid" in html and "2 active grants" in html
    assert "film 500/1" in html and "premium 1000/1" in html
    # #11 queue: 1 pending / 1 done / 1 failed + the newest error surfaced.
    assert "1 pending" in html and "1 done" in html and "1 failed" in html
    assert "boom: chat not found" in html
    # #12 catalog: 3 active, 1 takedown; per-source (over the whole catalog) + policy split in the blockquote.
    assert "3 active" in html and "1 taken down" in html
    assert "telegram 3" in html and "proxy 1" in html and "gated 1" in html
    # #13 complaints: 1 open, ⚠️ signal.
    assert "1 open" in html and "⚠️" in html


def test_metrics_headline_warns_on_failed_queue(monkeypatch):
    """A failed notification job flips the compact headline verdict to ⚠️ (the one operational glance signal)."""

    async def _run():
        engine, Session = await _make_store(seed=True)
        _bind(monkeypatch, Session)
        body = await _render_en()
        await engine.dispose()
        return body

    html = md_to_html(asyncio.run(_run()))
    # headline line is the first line; it carries the ⚠️ verdict because a job is failed.
    assert "⚠️" in html.splitlines()[0]


def test_metrics_complaints_clear(monkeypatch):
    """Zero open complaints ⇒ a calm 'none open' line, no ⚠️ from the complaints gauge."""

    async def _run():
        engine, Session = await _make_store(seed=False)
        async with Session() as db:
            db.add(NotificationJob(kind="broadcast", status="done"))  # queue ok ⇒ ✅ headline
            await db.commit()
        _bind(monkeypatch, Session)
        body = await _render_en()
        await engine.dispose()
        return body

    html = md_to_html(asyncio.run(_run()))
    assert "none open" in html
    # headline is ✅ (no failed job) — the complaints ⚠️ is absent.
    assert html.splitlines()[0].count("⚠️") == 0


# ─────────────────────────────── graceful degradation ───────────────────────────────


def test_metrics_degrades_when_store_broken(monkeypatch):
    """A sessionmaker that raises ⇒ EVERY probe renders its 'unavailable' line; the section never blanks / crashes."""

    class _BrokenSession:
        async def __aenter__(self):
            raise RuntimeError("db down")

        async def __aexit__(self, *a):
            return False

    def _broken_factory():
        return _BrokenSession()

    _bind(monkeypatch, _broken_factory)
    body = asyncio.run(_render_en())
    html = md_to_html(body)
    _assert_balanced(html)
    # Each probe degraded independently to its own "unavailable" line — the body is non-empty and stable.
    assert "unavailable" in html
    assert body.strip()  # never blank


def test_metrics_degrades_when_tables_missing(monkeypatch):
    """An empty schema (no tables created) ⇒ each probe's query errors → 'unavailable', never a crash."""

    async def _run():
        engine = create_async_engine(
            "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        _bind(monkeypatch, Session)
        body = await _render_en()
        await engine.dispose()
        return body

    html = md_to_html(asyncio.run(_run()))
    _assert_balanced(html)
    assert "unavailable" in html


# ─────────────────────────────── navigation through the shell ───────────────────────────────


def test_nav_to_metrics_edits_in_place(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)

    async def _run():
        engine, Session = await _make_store(seed=True)
        _bind(monkeypatch, Session)
        cb = _FakeCallback(777, _FakeBot(), data=f"{_CB_NAV_PREFIX}metrics")
        await getme_navigate(cb)
        await engine.dispose()
        return cb

    cb = asyncio.run(_run())
    assert len(cb.message.edits) == 1  # edited in place, not re-sent
    edit = cb.message.edits[0]
    html = md_to_html(edit["text"])
    _assert_balanced(html)
    # the section title header (shell-prepended, uz default locale) + a real seeded metric figure (uz funnel line)
    assert "Ko'rsatkichlar" in html
    assert "1 yangi" in html and "1 faol" in html
    # ⬅️ back row appended by the shell
    flat = [b for row in edit["reply_markup"].inline_keyboard for b in row]
    assert any(b.callback_data == _CB_NAV_HOME for b in flat)
    assert cb.answers  # spinner stopped


def test_nav_to_metrics_fail_closed(monkeypatch):
    """A non-admin's stale keyboard tap on the metrics nav is denied — no section leaks."""
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    cb = _FakeCallback(555, _FakeBot(), data=f"{_CB_NAV_PREFIX}metrics")
    asyncio.run(getme_navigate(cb))
    assert not cb.message.edits  # nothing rendered
    assert cb.answers and cb.answers[0].get("show_alert") is True


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
