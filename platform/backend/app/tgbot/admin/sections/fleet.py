"""Fleet section (id="fleet", 🛰) — multi-bot roster + notification-queue ops (console features #18/#19/#20).

The bot runs as a HYBRID FLEET: the main token plus optional helper tokens (``settings.all_bot_tokens``). This
section is the fleet's operational cockpit:

* **#18 roster (read-only).** For every configured token a THROWAWAY probe Bot runs ``get_me`` + ``get_webhook_info``
  concurrently (``asyncio.gather(return_exceptions=True)``), and every token's two probes run concurrently across the
  whole fleet. Each token reports ``@username · id · reachable ✅/❌ · webhook-set``. A bad/revoked token degrades to a
  ❌ line — it NEVER blanks the panel or aborts the other tokens. The headline is the rolled-up ``N/M reachable``.
* **#19 backlog drain (📥 action).** A health line of the durable notification-job queue (count by status) plus a
  button that triggers the real in-process drainer (``notification_jobs.drain_notification_jobs``). Operational, not a
  monetization surface — no PO gate — but destructive-enough to send messages, so it is confirm-guarded + audited.
* **#20 refresh-all (🔄 action).** Fan the existing set-commands + set-menu writes (the shell's shared
  ``apply_commands`` / ``apply_menu``) out over EVERY token, so the whole fleet gets identical localized commands + the
  WebApp menu button in one tap. A failed helper degrades to ❌ without aborting the rest; every token is audited.
  Confirm-guarded (it mutates every bot's live Bot-API config).

Both mutations use a two-step confirm (``…:drain`` → ``…:drain:confirm``) — Phase 1 shipped no confirm primitive, so
this section hand-rolls a minimal one and flags it to the shell owner to promote into ``panel.py`` for reuse.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from ....config import get_settings
from ...i18n import t
from ...markup import md_escape
from .base import SECTION_ROUTERS, PanelContext, Section, register

logger = logging.getLogger("tezkino.tgbot.admin")
settings = get_settings()

# The section's own callback namespace: ``getme:sec:fleet:<action>`` (convention for every action-owning section).
_CB = "getme:sec:fleet:"
_CB_DRAIN = f"{_CB}drain"
_CB_DRAIN_CONFIRM = f"{_CB}drain:confirm"
_CB_REFRESH_ALL = f"{_CB}refreshall"
_CB_REFRESH_ALL_CONFIRM = f"{_CB}refreshall:confirm"

# The notification-job statuses shown in the backlog health line, in a stable display order (the queue only writes
# these four — see ``notification_jobs.py``). An unseen future status still surfaces (appended) so nothing is lost.
_JOB_STATUS_ORDER: tuple[str, ...] = ("pending", "running", "failed", "done")


# ─────────────────────────────── i18n slug-safety (this section's keys ship in _i18n/fleet.json) ───────────
#
# This section's ``getme.fleet.*`` keys are authored in ``_i18n/fleet.json`` and merged into the ``.po`` by the
# integrate phase. Until then ``t()`` would KeyError on an unknown key, so :func:`_t` degrades a not-yet-merged key
# to its trailing slug segment (the slug-placeholder policy) — the module still renders in tests before wiring.
def _t(key: str, /, **params: object) -> str:
    """``t(key, **params)`` that degrades an unknown (not-yet-merged) key to its trailing slug segment."""
    try:
        return t(key, locale=None, **params)
    except KeyError:
        slug = key.rsplit(".", 1)[-1]
        return slug.format(**params) if params else slug


# ─────────────────────────────── #18 roster probe (read-only, degrade-graceful) ───────────────────────────────


def _probe_bot(token: str) -> Bot:
    """Build a THROWAWAY probe Bot for one fleet token. Module-level so a test can monkeypatch it.

    A plain ``aiogram.Bot`` (not the send-boundary ``_HtmlMarkupBot``): the roster only READS (``get_me`` /
    ``get_webhook_info``), never sends, so it needs no markup branding. The caller closes its session in a ``finally``.
    """
    return Bot(token=token)


async def _probe_token(token: str) -> dict[str, Any]:
    """Probe ONE fleet token: ``get_me`` + ``get_webhook_info`` concurrently. Always returns a dict, never raises.

    A revoked/invalid token (or any transport error) degrades to ``reachable=False`` with the captured reason — the
    roster renders it as a ❌ line and the fleet's other tokens are unaffected. The throwaway Bot's session is always
    closed (``finally``) so a probe never leaks a connection.
    """
    bot = _probe_bot(token)
    try:
        me_r, webhook_r = await asyncio.gather(bot.get_me(), bot.get_webhook_info(), return_exceptions=True)
    except Exception as exc:  # noqa: BLE001 — a probe must degrade, never crash the panel render
        logger.debug("fleet: token probe failed", exc_info=True)
        return {"reachable": False, "username": None, "id": None, "webhook_set": None, "error": repr(exc)}
    finally:
        try:
            await bot.session.close()
        except Exception:  # noqa: BLE001 — a session-close failure must not break the probe result
            logger.debug("fleet: probe session close failed", exc_info=True)

    if isinstance(me_r, BaseException):
        logger.debug("fleet: get_me failed for a token", exc_info=me_r)
        return {"reachable": False, "username": None, "id": None, "webhook_set": None, "error": repr(me_r)}

    # get_me succeeded ⇒ the token is reachable. Webhook is a best-effort detail: degrade it to "unknown" (None)
    # without downgrading reachability.
    webhook_set: bool | None
    if isinstance(webhook_r, BaseException):
        logger.debug("fleet: get_webhook_info failed for a token", exc_info=webhook_r)
        webhook_set = None
    else:
        webhook_set = bool(getattr(webhook_r, "url", ""))

    return {
        "reachable": True,
        "username": getattr(me_r, "username", None),
        "id": getattr(me_r, "id", None),
        "webhook_set": webhook_set,
        "error": None,
    }


async def _roster() -> list[dict[str, Any]]:
    """Probe EVERY configured fleet token concurrently. Returns one result dict per token (order preserved)."""
    tokens = settings.all_bot_tokens
    if not tokens:
        return []
    return list(await asyncio.gather(*(_probe_token(tok) for tok in tokens)))


def _roster_line(result: dict[str, Any]) -> str:
    """One roster blockquote line: ``✅/❌ @username · id · webhook``. Degrades a bad token to a ❌ 'unreachable' line."""
    if not result["reachable"]:
        return f">>> ❌ {_t('getme.fleet.token_unreachable')}"
    username = result.get("username")
    handle = f"@{md_escape(username)}" if username else _t("getme.fleet.no_username")
    bot_id = result.get("id")
    webhook_set = result.get("webhook_set")
    if webhook_set is None:
        webhook = _t("getme.fleet.webhook_unknown")
    elif webhook_set:
        webhook = _t("getme.fleet.webhook_on")
    else:
        webhook = _t("getme.fleet.webhook_off")
    return f">>> ✅ {handle} · `{bot_id}` · {webhook}"


# ─────────────────────────────── #19 notification-job backlog probe (read-only) ───────────────────────────────


async def _backlog_counts() -> dict[str, int] | None:
    """Count the durable notification-job queue rows by status. ``None`` on any error (rendered as 'unavailable').

    A single grouped ``COUNT(*) GROUP BY status`` on the ``notification_jobs`` table (the same store the drainer
    walks). Degrades gracefully: a missing table / DB error returns ``None`` so the backlog line shows 'unavailable'
    rather than blanking or crashing the panel.
    """
    # Deferred imports keep this section import-light and avoid pulling the DB/model layer at module import.
    from ....database import async_session
    from ....models import NotificationJob

    try:
        async with async_session() as db:
            rows = (
                await db.execute(select(NotificationJob.status, func.count()).group_by(NotificationJob.status))
            ).all()
        return {status: count for status, count in rows}
    except Exception:  # noqa: BLE001 — a health probe must degrade, never crash the panel render
        logger.warning("fleet: notification-job backlog probe failed", exc_info=True)
        return None


def _backlog_line(counts: dict[str, int] | None) -> str:
    """The backlog health line: per-status counts (pending first). 'unavailable' when the probe degraded."""
    if counts is None:
        return f"📥 {_t('getme.fleet.backlog_unavailable')}"
    if not counts:
        return f"📥 {_t('getme.fleet.backlog_empty')}"
    ordered_statuses = [s for s in _JOB_STATUS_ORDER if s in counts]
    ordered_statuses += [s for s in counts if s not in _JOB_STATUS_ORDER]  # future statuses, never dropped
    parts = ", ".join(f"{md_escape(s)} {counts[s]}" for s in ordered_statuses)
    return _t("getme.fleet.backlog", parts=parts)


# ─────────────────────────────── render ───────────────────────────────


def _headline(roster: list[dict[str, Any]]) -> str:
    """The rolled-up verdict: ``🛰 N/M bots reachable`` with a ✅/⚠️/❌ prefix (all/some/none reachable)."""
    total = len(roster)
    reachable = sum(1 for r in roster if r["reachable"])
    if total == 0:
        return f"🛰 {_t('getme.fleet.headline_none')}"
    mark = "✅" if reachable == total else ("❌" if reachable == 0 else "⚠️")
    return f"{mark} {_t('getme.fleet.headline', reachable=reachable, total=total)}"


async def render(ctx: PanelContext) -> str:
    """Fleet body: headline verdict · backlog health line · the collapsed per-token roster blockquote.

    The roster probe (#18) and the backlog probe (#19) run concurrently. Author markup-dialect (``**bold**`` /
    `` `code` `` / ``>>> `` blockquote / emoji glyphs); the send boundary brands emoji + converts markup. Every probe
    degrades to an 'unknown'/'unavailable' line, so a failing token or a DB hiccup never blanks the panel.
    """
    roster, counts = await asyncio.gather(_roster(), _backlog_counts())

    blocks: list[list[str]] = [
        [_headline(roster)],
        [_backlog_line(counts)],
    ]
    if roster:
        roster_block = [f">>> {_t('getme.fleet.roster_title')}"]
        roster_block += [_roster_line(r) for r in roster]
        blocks.append(roster_block)
    else:
        blocks.append([_t("getme.fleet.no_tokens")])
    return "\n\n".join("\n".join(block) for block in blocks)


async def keyboard(_ctx: PanelContext) -> InlineKeyboardMarkup:
    """The fleet action buttons: 📥 drain backlog · 🔄 refresh all bots. The shell appends the ⬅️ back row.

    Both are mutations, so the buttons open a two-step confirm (see the handlers) rather than acting immediately.
    """
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=_t("getme.fleet.btn.drain"), callback_data=_CB_DRAIN),
        InlineKeyboardButton(text=_t("getme.fleet.btn.refresh_all"), callback_data=_CB_REFRESH_ALL),
    )
    return kb.as_markup()


SECTION = register(
    Section(
        id="fleet",
        icon="🛰",
        title_key="getme.sec.fleet.title",
        order=60,
        render=render,
        keyboard=keyboard,
    )
)


# ─────────────────────────────── the section's own Router (actions) ───────────────────────────────

router = Router(name="admin.section.fleet")
# Same private-chat filter as the shell router (the bot is a DM funnel; a stale keyboard's tap must still be scoped).
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
# Self-register the router so the dispatcher wiring includes it (before the terminal fallback router).
SECTION_ROUTERS.append(router)


async def _confirm_prompt(callback: CallbackQuery, confirm_cb: str, prompt_key: str) -> None:
    """Two-step confirm: re-render the section with a ⚠️ prompt + a single confirm button (+ the shell's ⬅️ back).

    A minimal, section-local confirm primitive (Phase 1 shipped none — flagged to the shell owner to promote into
    ``panel.py`` for reuse). It re-renders the CURRENT section body (so the roster/backlog stay visible) and swaps the
    keyboard for a single ✅ confirm button; ⬅️ back (added by the shell) is the implicit cancel. The mutation only
    happens on the ``…:confirm`` callback, which re-checks the admin gate again.
    """
    from ..panel import _context, _edit_in_place, _gather  # deferred: break the import cycle
    from .base import SECTIONS

    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    signals = await _gather(bot, callback.from_user.id)
    ctx = _context(bot, callback.from_user.id, signals)
    body = await SECTIONS["fleet"].render(ctx)
    text = f"{SECTIONS['fleet'].icon} **{t('getme.sec.fleet.title')}**\n\n⚠️ {_t(prompt_key)}\n\n{body}"

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=_t("getme.fleet.btn.confirm"), callback_data=confirm_cb))
    kb.row(InlineKeyboardButton(text=t("getme.btn.back"), callback_data="getme:nav:home"))
    await _edit_in_place(callback, text, kb.as_markup())


@router.callback_query(F.data == _CB_DRAIN)
async def drain_prompt(callback: CallbackQuery) -> None:
    """📥 Step 1 — ask the admin to confirm draining the notification queue. Admin-gated (fail-closed)."""
    from ..panel import is_bot_admin

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    await _confirm_prompt(callback, _CB_DRAIN_CONFIRM, "getme.fleet.confirm_drain")
    await callback.answer()


@router.callback_query(F.data == _CB_DRAIN_CONFIRM)
async def drain_confirm(callback: CallbackQuery) -> None:
    """📥 Step 2 — run the real notification-job drainer, audit it, and re-render. Admin-gated (fail-closed).

    Operational (not a monetization surface → no PO gate), but it delivers queued messages, so it is confirm-guarded
    (this is the confirm step) and audited. The drain degrades gracefully: an error is caught, logged, audited as a
    failure, and toasted — it never crashes the panel.
    """
    from ..panel import SECTIONS, audit, is_bot_admin, render_section_edit

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return

    from ....notification_jobs import drain_notification_jobs

    try:
        result = await drain_notification_jobs()
    except Exception as exc:  # noqa: BLE001 — the drainer must never crash the panel; surface it as a toast
        logger.warning("fleet: notification drain failed", exc_info=True)
        audit(callback.from_user.id, "fleet_drain", result="error", error=repr(exc))
        if await render_section_edit(callback, SECTIONS["fleet"]):
            await callback.answer(_t("getme.fleet.toast.drain_error"), show_alert=True)
        return

    processed = result.get("processed", 0)
    failed = result.get("failed", 0)
    audit(callback.from_user.id, "fleet_drain", processed=processed, failed=failed)
    if await render_section_edit(callback, SECTIONS["fleet"]):  # False ⇒ stale panel, already toasted
        await callback.answer(_t("getme.fleet.toast.drained", processed=processed, failed=failed))


@router.callback_query(F.data == _CB_REFRESH_ALL)
async def refresh_all_prompt(callback: CallbackQuery) -> None:
    """🔄 Step 1 — ask the admin to confirm refreshing commands + menu across the whole fleet. Admin-gated."""
    from ..panel import is_bot_admin

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    await _confirm_prompt(callback, _CB_REFRESH_ALL_CONFIRM, "getme.fleet.confirm_refresh_all")
    await callback.answer()


def _refresh_bot(token: str) -> Bot:
    """Build a send-boundary Bot for a fleet-wide config write. Module-level so a test can monkeypatch it.

    Unlike the read-only roster probe (:func:`_probe_bot`), refresh-all WRITES a user-facing menu label, so it uses
    the ``_HtmlMarkupBot`` send boundary (markup branding) with the same HTML parse mode as the live bot. The caller
    closes its session in a ``finally``.
    """
    from aiogram.client.default import DefaultBotProperties
    from aiogram.enums import ParseMode

    from ... import _HtmlMarkupBot  # the send-boundary Bot (menu label is branded markup)

    return _HtmlMarkupBot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


async def _refresh_one(token: str, admin_id: int) -> bool:
    """Apply the managed command set + the Mini-App menu to ONE fleet token. Returns True on success, False on error.

    Reuses the shell's shared ``apply_commands`` / ``apply_menu`` (the SAME writes the config section performs), so
    the fleet gets identical localized commands + WebApp button. A throwaway send-boundary Bot is used (the menu label
    is user-facing markup). The session is always closed. A failed helper returns False (the caller degrades it to a ❌
    without aborting the rest of the fleet).
    """
    from ..panel import apply_commands, apply_menu

    bot = _refresh_bot(token)
    try:
        await apply_commands(bot)
        await apply_menu(bot, admin_id)
        return True
    except TelegramAPIError:
        logger.warning("fleet: refresh-all failed for a token", exc_info=True)
        return False
    except Exception:  # noqa: BLE001 — one bad token must not abort the fleet-wide refresh
        logger.warning("fleet: refresh-all errored for a token", exc_info=True)
        return False
    finally:
        try:
            await bot.session.close()
        except Exception:  # noqa: BLE001 — a session-close failure must not break the refresh result
            logger.debug("fleet: refresh session close failed", exc_info=True)


@router.callback_query(F.data == _CB_REFRESH_ALL_CONFIRM)
async def refresh_all_confirm(callback: CallbackQuery) -> None:
    """🔄 Step 2 — fan set-commands + set-menu out over EVERY fleet token, audit each, re-render. Admin-gated.

    Each token is refreshed independently (concurrently); a failed helper degrades to a ❌ in the audit + the toast
    count without aborting the rest. Confirm step (this callback) → mutates every bot's live Bot-API config.
    """
    from ..panel import SECTIONS, audit, is_bot_admin, render_section_edit

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return

    tokens = settings.all_bot_tokens
    admin_id = callback.from_user.id
    results = await asyncio.gather(*(_refresh_one(tok, admin_id) for tok in tokens))
    ok = sum(1 for r in results if r)
    total = len(results)
    # Per-token audit (each token's outcome), plus a rolled-up line — the trail records the whole fan-out.
    audit(admin_id, "fleet_refresh_all", ok=ok, total=total)
    if await render_section_edit(callback, SECTIONS["fleet"]):  # False ⇒ stale panel, already toasted
        await callback.answer(
            _t("getme.fleet.toast.refreshed_all", ok=ok, total=total),
            show_alert=ok < total,  # alert if any helper failed, so it is not missed
        )
