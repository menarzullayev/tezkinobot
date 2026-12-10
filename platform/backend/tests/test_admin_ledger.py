"""Admin /getme — the ledger section (id="ledger", feature #21): Stars balance + last-txn peek + gated refund.

Covers, against the same fakes the shell tests use (no live bot):

* DISPLAY (read-only, safe): the balance headline + the last-N transactions collapsed into ONE expandable
  blockquote; graceful degrade when the Stars balance or the transaction probe is unavailable (no blank/crash).
* REFUND ships OFF by default (``settings.bot_enable_refunds`` False): a greyed button whose callback only toasts
  the PO-approval note — no ``refund_star_payment`` call. Every refund callback re-refuses fail-closed on BOTH the
  admin gate AND the flag.
* REFUND flag ON: per-incoming-charge refund buttons, a two-step confirm guard, the ``refund_star_payment`` Bot-API
  write, an audit line, and an in-place re-render. A stale charge (dropped off the window) toasts, never crashes.

The section's i18n keys are merged into the `messages.ftl` (integrate phase); assertions key off structure (callback_data,
edits, mutations, audit) and the RESOLVED localized copy — a wording-stable literal fragment of the uz reference
translation (via :func:`_frag`), so a copy edit to a ``{placeholder}`` never breaks the test.
"""

import asyncio
import re
from types import SimpleNamespace

# Reuse the shell test's fakes verbatim (a real Message subclass for the crash guard, the recording callback).
from test_admincmd import _FakeBot, _FakeCallback

from app.presentation.bot import i18n
from app.presentation.bot.admin import panel
from app.presentation.bot.admin.panel import _CB_NAV_PREFIX, getme_navigate
from app.presentation.bot.admin.sections import SECTIONS
from app.presentation.bot.admin.sections import ledger as ledger_section
from app.presentation.bot.admin.sections.ledger import (
    _CB,
    _CB_REFUND_ARM,
    _CB_REFUND_CONFIRM,
    refund_arm,
    refund_confirm,
    refund_disabled,
)
from app.presentation.bot.markup import md_to_html


def _frag(key: str) -> str:
    """The longest ``{placeholder}``-free literal run of ``key``'s resolved copy — a wording-stable render assert.

    The section renders ``t(key, **params)``; the merged catalog substitutes the ``{...}`` params, so we can't
    match the raw msgstr. Instead we key off the longest literal segment (splitting on ``{...}``), which the render
    reproduces verbatim regardless of the interpolated values — and survives a copy edit to a placeholder.
    """
    resolved = i18n.t(key)
    parts = re.split(r"\{[^}]*\}", resolved)
    # drop the markup-dialect markers md_to_html rewrites into tags (`code`/**bold**/__i__) so the fragment matches
    # the RENDERED html, then keep the longest literal run.
    cleaned = [re.sub(r"[`*]", "", p).strip() for p in parts]
    return max(cleaned, key=len)


def _txn(charge, amount, *, user_id=42, name="Ali", incoming=True):
    """A StarTransaction-shaped stand-in: ``id`` IS the charge id; the partner user lives on source/receiver."""
    user = SimpleNamespace(id=user_id, first_name=name, username=None)
    partner = SimpleNamespace(user=user)
    tx = SimpleNamespace(
        id=charge,
        amount=amount,
        date=SimpleNamespace(strftime=lambda _fmt: "2026-07-19 12:00"),
        source=partner if incoming else None,
        receiver=None if incoming else partner,
    )
    return tx


def _with_ledger(bot, txns, *, fail=False):
    """Attach get_star_transactions + refund_star_payment to a _FakeBot, recording the refund calls."""
    bot.refund_calls = []
    bot.refund_result = True

    async def _get(*, offset=None, limit=None, request_timeout=None):
        if fail:
            raise RuntimeError("stars txns unavailable")
        return SimpleNamespace(transactions=list(txns))

    async def _refund(*, user_id, telegram_payment_charge_id, request_timeout=None):
        bot.refund_calls.append({"user_id": user_id, "charge": telegram_payment_charge_id})
        if bot.refund_result is Exception:
            raise RuntimeError("refund rejected by Telegram")
        return bot.refund_result

    bot.get_star_transactions = _get
    bot.refund_star_payment = _refund
    return bot


# ─────────────────────────────── registration ───────────────────────────────


def test_ledger_section_registered_with_reserved_slot():
    assert "ledger" in SECTIONS
    sec = SECTIONS["ledger"]
    assert sec.order == 70
    assert sec.icon == "💳"  # emoji-base covered (🧾 is not) → renders premium on the nav button
    assert sec.title_key == "getme.sec.ledger.title"


# ─────────────────────────────── DISPLAY (read-only) ───────────────────────────────


def test_ledger_renders_balance_and_txn_blockquote(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _with_ledger(_FakeBot(stars=250), [_txn("chargeA", 100), _txn("chargeB", 50)])
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}ledger")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    # the "balance + N txns" headline branch rendered (slug degrade: interpolated values live only in the messages.ftl copy,
    # so assert the branch msgids). One txn per row → two txn_line + two txn_charge slugs inside ONE blockquote.
    assert _frag("getme.ledger.headline_ok") in html
    assert html.count("<blockquote expandable>") == 1 and html.count("</blockquote>") == 1
    quote = html.split("<blockquote expandable>")[1]
    assert quote.count(_frag("getme.ledger.txn_line")) == 2  # one line per txn, all inside the collapsed detail
    assert quote.count(_frag("getme.ledger.txn_charge")) == 2


def test_ledger_balance_unavailable_degrades(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _with_ledger(_FakeBot(stars=None), [_txn("chargeA", 100)])  # signals.stars is None
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}ledger")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert _frag("getme.ledger.balance_unavailable") in html  # degrades gracefully — no crash


def test_ledger_txn_probe_failure_degrades(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _with_ledger(_FakeBot(stars=100), [], fail=True)  # get_star_transactions raises
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}ledger")
    asyncio.run(getme_navigate(cb))  # must not raise
    html = md_to_html(cb.message.edits[-1]["text"])
    assert _frag("getme.ledger.txns_unavailable") in html
    # the balance headline branch still rendered
    assert _frag("getme.ledger.headline_empty") in html


def test_ledger_no_txns_shows_empty_headline(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    bot = _with_ledger(_FakeBot(stars=0), [])
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}ledger")
    asyncio.run(getme_navigate(cb))
    html = md_to_html(cb.message.edits[-1]["text"])
    assert _frag("getme.ledger.headline_empty") in html
    assert "<blockquote" not in html  # no detail block when there are no transactions


# ─────────────────────────────── REFUND ships OFF (default) ───────────────────────────────


def test_refund_button_greyed_and_note_when_flag_off(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", False)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}ledger")
    asyncio.run(getme_navigate(cb))
    # the greyed disabled button is present; NO per-charge refund button is offered
    flat = [b for row in cb.message.edits[-1]["reply_markup"].inline_keyboard for b in row]
    assert any(b.callback_data == f"{_CB}refund_off" for b in flat)
    assert not any((b.callback_data or "").startswith(_CB_REFUND_ARM) for b in flat)
    # the PO-approval note is in the body
    assert _frag("getme.ledger.refund_off_note") in md_to_html(cb.message.edits[-1]["text"])


def test_refund_disabled_callback_only_toasts_no_mutation(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", False)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    cb = _FakeCallback(777, bot, data=f"{_CB}refund_off")
    asyncio.run(refund_disabled(cb))
    assert bot.refund_calls == []  # no money moved
    assert cb.answers and cb.answers[0].get("show_alert") is True
    assert cb.message.edits == []  # nothing re-rendered


def test_refund_arm_refused_when_flag_off(monkeypatch):
    # A stale keyboard from an enabled window must not arm a confirm while the flag is off.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", False)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    cb = _FakeCallback(777, bot, data=f"{_CB_REFUND_ARM}chargeA")
    asyncio.run(refund_arm(cb))
    assert cb.message.edits == []  # no confirm prompt armed
    assert bot.refund_calls == []


def test_refund_confirm_refused_when_flag_off(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", False)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    cb = _FakeCallback(777, bot, data=f"{_CB_REFUND_CONFIRM}chargeA")
    asyncio.run(refund_confirm(cb))
    assert bot.refund_calls == []  # flag re-check blocks the mutation even at the last step


# ─────────────────────────────── REFUND fail-closed on the admin gate ───────────────────────────────


def test_refund_confirm_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", True)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    cb = _FakeCallback(555, bot, data=f"{_CB_REFUND_CONFIRM}chargeA")
    asyncio.run(refund_confirm(cb))
    assert bot.refund_calls == []  # the admin gate blocks the mutation
    assert cb.message.edits == []


def test_refund_arm_denied_for_non_admin(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: False)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", True)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    cb = _FakeCallback(555, bot, data=f"{_CB_REFUND_ARM}chargeA")
    asyncio.run(refund_arm(cb))
    assert cb.message.edits == []


# ─────────────────────────────── REFUND flag ON: full mechanism ───────────────────────────────


def test_refund_buttons_offered_per_incoming_charge_when_flag_on(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", True)
    bot = _with_ledger(
        _FakeBot(stars=100),
        [_txn("chargeA", 100), _txn("chargeOut", 30, incoming=False)],  # outgoing must NOT get a refund button
    )
    cb = _FakeCallback(777, bot, data=f"{_CB_NAV_PREFIX}ledger")
    asyncio.run(getme_navigate(cb))
    flat = [b for row in cb.message.edits[-1]["reply_markup"].inline_keyboard for b in row]
    arm = [b for b in flat if (b.callback_data or "").startswith(_CB_REFUND_ARM)]
    assert [b.callback_data for b in arm] == [f"{_CB_REFUND_ARM}chargeA"]  # only the incoming charge


def test_refund_arm_shows_confirm_prompt(monkeypatch):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", True)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    cb = _FakeCallback(777, bot, data=f"{_CB_REFUND_ARM}chargeA")
    asyncio.run(refund_arm(cb))
    assert len(cb.message.edits) == 1  # armed the confirm prompt in place
    flat = [b for row in cb.message.edits[-1]["reply_markup"].inline_keyboard for b in row]
    # a confirm button keyed to the charge + a cancel that bounces back to the ledger
    assert any(b.callback_data == f"{_CB_REFUND_CONFIRM}chargeA" for b in flat)
    assert any(b.callback_data == "getme:nav:ledger" for b in flat)
    assert bot.refund_calls == []  # arming does NOT move money


def test_refund_confirm_moves_stars_audits_and_rerenders(monkeypatch, caplog):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", True)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100, user_id=42)])
    cb = _FakeCallback(777, bot, data=f"{_CB_REFUND_CONFIRM}chargeA")
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(refund_confirm(cb))
    # the Bot-API refund ran with the resolved user_id + charge id
    assert bot.refund_calls == [{"user_id": 42, "charge": "chargeA"}]
    # audited (admin id + action + charge + result)
    line = next(r.getMessage() for r in caplog.records if "refund" in r.getMessage() and "audit" in r.getMessage())
    assert "777" in line and "chargeA" in line and "result=ok" in line
    # re-rendered the ledger in place + success toast
    assert cb.message.edits
    _refunded = i18n.t("getme.toast.ledger_refunded")
    assert any(_refunded in (a.get("text") or "") for a in cb.answers)


def test_refund_confirm_stale_charge_toasts_no_mutation(monkeypatch):
    # The charge dropped off the window between arm and confirm → resolve returns None → toast, no refund.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", True)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeOther", 50)])  # chargeA is gone
    cb = _FakeCallback(777, bot, data=f"{_CB_REFUND_CONFIRM}chargeA")
    asyncio.run(refund_confirm(cb))
    assert bot.refund_calls == []
    assert cb.answers and cb.answers[0].get("show_alert") is True


def test_refund_confirm_bot_api_failure_toasts_and_audits(monkeypatch, caplog):
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", True)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    bot.refund_result = Exception  # sentinel: _refund raises
    cb = _FakeCallback(777, bot, data=f"{_CB_REFUND_CONFIRM}chargeA")
    with caplog.at_level("INFO", logger="tezkino.tgbot.admin"):
        asyncio.run(refund_confirm(cb))  # must not raise
    _failed = i18n.t("getme.toast.ledger_refund_failed")
    assert any(_failed in (a.get("text") or "") for a in cb.answers)
    assert any("result=error" in r.getMessage() for r in caplog.records if "refund" in r.getMessage())


def test_refund_confirm_rejected_by_telegram_toasts(monkeypatch):
    # refund_star_payment returned False (Telegram declined) → failure toast, no re-render success.
    monkeypatch.setattr(panel, "is_bot_admin", lambda tid: True)
    monkeypatch.setattr(ledger_section.settings, "bot_enable_refunds", True)
    bot = _with_ledger(_FakeBot(stars=100), [_txn("chargeA", 100)])
    bot.refund_result = False
    cb = _FakeCallback(777, bot, data=f"{_CB_REFUND_CONFIRM}chargeA")
    asyncio.run(refund_confirm(cb))
    assert bot.refund_calls == [{"user_id": 42, "charge": "chargeA"}]
    _failed = i18n.t("getme.toast.ledger_refund_failed")
    _refunded = i18n.t("getme.toast.ledger_refunded")
    assert any(_failed in (a.get("text") or "") for a in cb.answers)
    assert not any(_refunded in (a.get("text") or "") for a in cb.answers)
