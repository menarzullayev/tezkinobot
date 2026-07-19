"""Ledger section (id="ledger") — Stars balance + last-transactions peek, with a fail-closed refund entry point.

Feature #21 of the /getme console. Two halves:

* DISPLAY (safe, read-only): the Stars balance (from the shared ``ctx.signals.stars``) plus the last N
  ``get_star_transactions`` (payer · amount · charge id · date) rendered in a collapsed expandable blockquote. Both
  probes DEGRADE GRACEFULLY — a Stars-API hiccup renders an "unavailable" line, never a blank or crashed panel.
* REFUND (⚠️PO — money-moving): a per-transaction refund entry point keyed by ``telegram_payment_charge_id``
  (``refund_star_payment``). This is a monetization/policy decision (ADR-018), so it SHIPS OFF: gated behind the new
  ``settings.bot_enable_refunds`` flag (default False) AND a two-step confirm guard. Flag off ⇒ the button renders
  greyed/disabled with a "PO/council approval required" note and every refund callback is refused. The mechanism is
  built fully; the policy is deliberately deferred to the PO.

Author markup-dialect text (``**bold**`` / `` `code` `` / ``>>> `` blockquote / emoji glyphs); the send boundary
brands emoji + converts markup. Interpolated dynamic values (payer names, charge ids) are ``md_escape``'d here.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ....config import get_settings
from ... import i18n
from ...i18n import t
from ...markup import md_escape
from .base import SECTION_ROUTERS, PanelContext, Section, register

settings = get_settings()
logger = logging.getLogger("tezkino.tgbot.admin")


def _register_i18n_keys() -> None:
    """Register this section's i18n keys as reference keys so ``t()`` degrades to the slug until the `.po` is wired.

    The section authors its strings in ``_i18n/ledger.json`` (uz reference + ru/en/kk); the integrate phase merges
    them into the gettext ``.po``. Until that merge, a key absent from EVERY catalog would make ``t()`` raise
    ``KeyError`` (dev fail-loud) — which would break the shell dashboard render the moment this section is registered
    (the shell calls ``t(section.title_key)`` for the nav grid). Adding the keys to ``i18n._REFERENCE_KEYS`` makes an
    unresolved key echo its slug (the documented slug-placeholder degrade) instead of raising, so the section renders
    standalone AND never crashes another surface pre-integration. Best-effort: a missing/corrupt json is ignored.
    """
    try:
        path = Path(__file__).parent / "_i18n" / "ledger.json"
        keys = frozenset(json.loads(path.read_text(encoding="utf-8")).keys())
    except Exception:  # noqa: BLE001 — a bootstrap read must never block import of the section
        logger.debug("getme ledger: i18n key bootstrap skipped", exc_info=True)
        return
    i18n._REFERENCE_KEYS = i18n._REFERENCE_KEYS | keys


_register_i18n_keys()

# How many transactions to peek (one screen; the raw detail collapses into an expandable blockquote).
_TXN_LIMIT = 10

# The section's own callback namespace: ``getme:sec:ledger:<action>``.
_CB = "getme:sec:ledger:"
# A refund is a TWO-STEP guarded mutation: the arm step shows the confirm prompt, the confirm step moves the Stars.
# The charge id (a Bot-API ``telegram_payment_charge_id``, [A-Za-z0-9_-]) rides in the callback tail, so it never
# collides with the fixed ``:confirm`` sentinel token below.
_CB_REFUND_ARM = f"{_CB}refund:"  # + <charge_id>
_CB_REFUND_CONFIRM = f"{_CB}refundok:"  # + <charge_id>


@dataclass(frozen=True, slots=True)
class _Txn:
    """A flattened Stars transaction row: only the fields the ledger view + refund path need."""

    charge_id: str
    amount: int
    incoming: bool  # True = a payment INTO the bot (refundable), False = an outgoing debit
    user_id: int | None  # the counterparty user id (needed for refund_star_payment); None = not a user partner
    who: str  # a display label for the counterparty (name or "unknown")
    date: str  # a pre-formatted short date string


def _partner(tx: Any) -> Any:
    """The counterparty side of a transaction: ``source`` for an incoming payment, else ``receiver``."""
    return getattr(tx, "source", None) or getattr(tx, "receiver", None)


def _flatten(tx: Any) -> _Txn:
    """Flatten a raw aiogram ``StarTransaction`` into a :class:`_Txn`, defensively (unknown shapes → safe defaults).

    In the Bot API the getStarTransactions ``id`` IS the ``telegram_payment_charge_id`` used by refundStarPayment.
    The payer/payee is a ``TransactionPartnerUser`` on ``source`` (incoming) or ``receiver`` (outgoing); its
    ``.user`` carries the id + name. Anything absent degrades to an "unknown"/None default — never a crash.
    """
    charge_id = str(getattr(tx, "id", "") or "")
    amount = int(getattr(tx, "amount", 0) or 0)
    partner = _partner(tx)
    incoming = getattr(tx, "source", None) is not None
    user = getattr(partner, "user", None) if partner is not None else None
    user_id = getattr(user, "id", None)
    name = getattr(user, "first_name", None) or getattr(user, "username", None)
    who = str(name) if name else t("getme.ledger.who_unknown")
    raw_date = getattr(tx, "date", None)
    try:
        date = raw_date.strftime("%Y-%m-%d %H:%M") if raw_date is not None else "?"
    except Exception:  # noqa: BLE001 — a stringify hiccup must not sink the whole row
        date = "?"
    return _Txn(charge_id=charge_id, amount=amount, incoming=incoming, user_id=user_id, who=who, date=date)


async def _fetch_txns(bot: Bot, limit: int = _TXN_LIMIT) -> list[_Txn] | None:
    """Fetch the last ``limit`` Stars transactions, flattened. ``None`` = the probe failed (render "unavailable").

    Read-only. Degrades: any Bot-API / parse error logs at debug and returns ``None`` so the panel shows the
    "transactions unavailable" line instead of blanking or crashing.
    """
    try:
        result = await bot.get_star_transactions(limit=limit)
        raw = getattr(result, "transactions", None) or []
        return [_flatten(tx) for tx in raw]
    except Exception:  # noqa: BLE001 — a ledger probe must degrade, never crash the panel
        logger.debug("getme: get_star_transactions unavailable", exc_info=True)
        return None


def _sign(txn: _Txn) -> str:
    """A leading +/− so the direction of a row reads at a glance (incoming credit vs. outgoing debit)."""
    return "+" if txn.incoming else "−"


def _txn_blockquote(txns: list[_Txn]) -> list[str]:
    """The last-N transactions as ``>>> `` marker lines → ONE collapsed expandable blockquote (the raw detail)."""
    lines = [f">>> {t('getme.ledger.txns_title')}"]
    for txn in txns:
        who = md_escape(txn.who)
        line = t("getme.ledger.txn_line", sign=_sign(txn), amount=txn.amount, who=who, date=md_escape(txn.date))
        charge = t("getme.ledger.txn_charge", charge=md_escape(txn.charge_id)) if txn.charge_id else ""
        lines.append(f">>> {line}")
        if charge:
            lines.append(f">>> {charge}")
    return lines


async def render(ctx: PanelContext) -> str:
    """Ledger body: a headline verdict (balance + txn count), the collapsed txn detail, and the refund-gate note.

    The balance comes from the shared ``ctx.signals.stars`` (no re-fetch); the transactions are a cheap
    section-specific probe. Both degrade to an "unavailable" line. The refund-gate note is always shown so the admin
    understands WHY the refund affordance is (or isn't) live.
    """
    stars = ctx.signals["stars"]
    txns = await _fetch_txns(ctx.bot)

    blocks: list[list[str]] = []

    # Headline verdict line (✅/⚠️) — balance first, then the transaction summary.
    if stars is None:
        blocks.append([t("getme.ledger.balance_unavailable")])
    elif txns:
        blocks.append([t("getme.ledger.headline_ok", balance=stars, count=len(txns))])
    else:
        blocks.append([t("getme.ledger.headline_empty", balance=stars)])

    # The raw transaction detail (collapsed) or its unavailable line.
    if txns is None:
        blocks.append([t("getme.ledger.txns_unavailable")])
    elif txns:
        blocks.append(_txn_blockquote(txns))

    # The refund gate note (always present): why the refund button is greyed, or the pick-a-txn hint when enabled.
    if settings.bot_enable_refunds:
        blocks.append([t("getme.ledger.refund_pick_hint")])
    else:
        blocks.append([t("getme.ledger.refund_off_note")])

    return "\n\n".join("\n".join(block) for block in blocks)


async def keyboard(ctx: PanelContext) -> InlineKeyboardMarkup | None:
    """Refund buttons — one per REFUNDABLE (incoming) transaction when the flag is ON; a single greyed button when OFF.

    Flag OFF (the default): a single disabled-looking button that, when tapped, only toasts the "PO approval
    required" note (the callback re-refuses too). Flag ON: a refund button per incoming charge (armed → confirm).
    Degrades: if the txn probe failed while the flag is on, show the greyed button (nothing to refund safely).
    """
    kb = InlineKeyboardBuilder()

    if not settings.bot_enable_refunds:
        # SHIP OFF: a greyed entry point. The callback token still routes to a handler that re-refuses (fail-closed).
        kb.row(InlineKeyboardButton(text=t("getme.btn.ledger_refund_disabled"), callback_data=f"{_CB}refund_off"))
        return kb.as_markup()

    txns = await _fetch_txns(ctx.bot)
    refundable = [txn for txn in (txns or []) if txn.incoming and txn.charge_id and txn.user_id is not None]
    if not refundable:
        # Flag on but nothing safely refundable → still surface the greyed button so the panel isn't actionless.
        kb.row(InlineKeyboardButton(text=t("getme.btn.ledger_refund_disabled"), callback_data=f"{_CB}refund_off"))
        return kb.as_markup()

    for txn in refundable:
        kb.row(
            InlineKeyboardButton(
                text=t("getme.btn.ledger_refund", amount=txn.amount),
                callback_data=f"{_CB_REFUND_ARM}{txn.charge_id}",
            )
        )
    return kb.as_markup()


SECTION = register(
    Section(
        # Icon: the contract's reserved Phase-2 slot for ledger is 💳 (confirmed emoji-base covered → renders
        # premium). The 🧾 glyph is NOT carried by the emoji base (resolve_emoji_id → None ⇒ plain), so 💳 is used
        # for the branded nav button; 🧾 stays in the localized copy where a plain render is fine.
        id="ledger",
        icon="💳",
        title_key="getme.sec.ledger.title",
        order=70,
        render=render,
        keyboard=keyboard,
    )
)


# ─────────────────────────────── the section's own Router (refund action) ───────────────────────────────

router = Router(name="admin.section.ledger")
# Same private-chat filter as the shell router (the bot is a DM funnel; a stale keyboard's tap must still be scoped).
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
SECTION_ROUTERS.append(router)


async def _resolve_txn(bot: Bot, charge_id: str) -> _Txn | None:
    """Re-fetch the ledger and find the refundable txn for ``charge_id`` (re-validates it still exists + its user_id).

    The callback tail only carries the charge id (Bot-API callback_data is 64 bytes), so the amount + counterparty
    user id are resolved fresh at action time — which also guards against a stale keyboard (the txn dropped off the
    window ⇒ ``None`` ⇒ the handler toasts "transaction not found").
    """
    txns = await _fetch_txns(bot, limit=_TXN_LIMIT)
    if txns is None:
        return None
    for txn in txns:
        if txn.charge_id == charge_id and txn.incoming and txn.user_id is not None:
            return txn
    return None


@router.callback_query(F.data == f"{_CB}refund_off")
async def refund_disabled(callback: CallbackQuery) -> None:
    """The greyed refund button: refuse (flag OFF), re-check admin, and toast the PO-approval note. No mutation."""
    from ..panel import is_bot_admin

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    # Fail-closed on the flag too: even if wired, the button does nothing while refunds are disabled.
    await callback.answer(t("getme.toast.ledger_refund_off"), show_alert=True)


@router.callback_query(F.data.startswith(_CB_REFUND_ARM))
async def refund_arm(callback: CallbackQuery) -> None:
    """Step 1 of the guarded refund: show a confirm prompt (⚠️ Yes / Cancel). Admin-gated + flag-gated (fail-closed)."""
    from ..panel import is_bot_admin

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    if not settings.bot_enable_refunds:  # flag guard: a stale keyboard from an enabled window must not arm
        await callback.answer(t("getme.toast.ledger_refund_off"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None
    charge_id = (callback.data or "").removeprefix(_CB_REFUND_ARM)
    txn = await _resolve_txn(bot, charge_id)
    if txn is None:
        await callback.answer(t("getme.toast.ledger_txn_gone"), show_alert=True)
        return
    body = t("getme.ledger.confirm_body", amount=txn.amount, charge=md_escape(txn.charge_id))
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(
            text=t("getme.btn.ledger_refund_confirm"),
            callback_data=f"{_CB_REFUND_CONFIRM}{txn.charge_id}",
        ),
        InlineKeyboardButton(text=t("getme.btn.ledger_refund_cancel"), callback_data="getme:nav:ledger"),
    )
    from aiogram.types import Message

    message = callback.message
    if not isinstance(message, Message):  # panel older than 48h / inaccessible → degrade to the stale toast
        await callback.answer(t("getme.toast.ledger_txn_gone"), show_alert=True)
        return
    # ``body`` is RAW markup-dialect text: the ``_HtmlMarkupBot`` send boundary (EditMessageText interception) runs
    # md_to_html + emoji branding for us, exactly as it does for a section render — never hand-convert here.
    try:
        await message.edit_text(body, reply_markup=kb.as_markup())
    except Exception:  # noqa: BLE001 — an edit hiccup must not crash the handler; the confirm just fails to arm
        logger.debug("getme: refund confirm edit failed", exc_info=True)
        await callback.answer(t("getme.toast.ledger_txn_gone"), show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.startswith(_CB_REFUND_CONFIRM))
async def refund_confirm(callback: CallbackQuery) -> None:
    """Step 2 of the guarded refund: move the Stars via ``refund_star_payment``, audit, re-render. Fully gated."""
    from ..panel import SECTIONS, audit, is_bot_admin, render_section_edit

    if not is_bot_admin(callback.from_user.id):  # FAIL-CLOSED admin re-check on the mutating step
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    if not settings.bot_enable_refunds:  # FAIL-CLOSED flag re-check on the mutating step (defence in depth)
        await callback.answer(t("getme.toast.ledger_refund_off"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None
    charge_id = (callback.data or "").removeprefix(_CB_REFUND_CONFIRM)
    txn = await _resolve_txn(bot, charge_id)
    if txn is None or txn.user_id is None:
        await callback.answer(t("getme.toast.ledger_txn_gone"), show_alert=True)
        return

    try:
        ok = await bot.refund_star_payment(user_id=txn.user_id, telegram_payment_charge_id=txn.charge_id)
    except Exception:  # noqa: BLE001 — a failed refund must surface a toast + audit, never crash
        logger.debug("getme: refund_star_payment failed", exc_info=True)
        audit(callback.from_user.id, "refund", charge=charge_id, result="error")
        await callback.answer(t("getme.toast.ledger_refund_failed"), show_alert=True)
        return

    audit(callback.from_user.id, "refund", charge=charge_id, amount=txn.amount, result="ok" if ok else "rejected")
    if not ok:
        await callback.answer(t("getme.toast.ledger_refund_failed"), show_alert=True)
        return
    if await render_section_edit(callback, SECTIONS["ledger"]):  # re-render the ledger in place (crash-guarded)
        await callback.answer(t("getme.toast.ledger_refunded"))
