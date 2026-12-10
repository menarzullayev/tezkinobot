"""Diagnostics section (id="diagnostics", 🩺) — the call-plane observability cluster.

The old flat panel read all-green even while the MTProto/pyrotgfork pool was DEGRADED. This section closes that
lie: it probes the REAL call plane the funnel depends on (the pyrotgfork pool + storage channel, the
circuit breakers, the entitlement gate, the dual store) and rolls a single 🩺 verdict — ❌ when MTProto is
degraded or a webhook is set (a hybrid runs long-polling → a set webhook is a hijack red flag), ⚠️ on config
drift, else ✅. The heavy per-probe detail lives inside one expandable blockquote so the body stays one screen.

Feature map (see the section brief): #1 MTProto pool + storage-channel reachability (+ 🔁 force-reprobe action),
#2 circuit-breaker state, #3 entitlement-gate live resolve (⚠️ display-only, read-only), #4 storage-channel
admin-rights self-check, #5 dual-store readiness, #6 config-drift audit, #7 webhook deep-read + hijack flag.

EVERY probe degrades gracefully: an error/missing internal returns an "unknown"/"unavailable" line and logs at
debug — a failing probe NEVER blanks or crashes the panel. Independent live probes fan out via ``asyncio.gather``.
The one mutation (force-reprobe) is admin-gated (fail-closed re-check) and audit-logged; it is non-destructive
(it only refreshes a read cache) so it needs no confirm guard.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.config import get_settings
from app.presentation.bot.i18n import t as _t_real
from app.presentation.bot.markup import md_escape
from .base import SECTION_ROUTERS, PanelContext, Section, register

logger = logging.getLogger(__name__)
settings = get_settings()


# ─────────────────────────────── i18n slug-safety (this section's keys ship in _i18n/diagnostics.json) ───────
#
# This section's ``getme.diagnostics.*`` (+ ``getme.sec.diagnostics.title`` / ``getme.btn.reprobe`` /
# ``getme.toast.reprobed``) keys are authored in ``_i18n/diagnostics.json`` and merged into the ``messages.ftl`` by the
# integrate phase. Until then ``i18n.t`` would ``KeyError`` on a not-yet-merged key, so :func:`t` degrades an
# unknown key to its trailing slug segment (the slug-placeholder policy) — the module always renders (in tests
# before wiring, and never crashing the live panel).
def t(key: str, /, **params: str | int) -> str:
    """``i18n.t(key, **params)`` that degrades an unknown (not-yet-merged) key to its trailing slug segment."""
    try:
        # ``**params`` are format args (str/int); mypy can't rule out a ``locale`` collision with the real ``t``'s
        # keyword-only ``locale: str | None``, but this wrapper never forwards a ``locale`` — the args are template
        # substitutions only.
        return _t_real(key, **params)  # type: ignore[arg-type]
    except KeyError:
        slug = key.rsplit(".", 1)[-1]
        try:
            return slug.format(**params) if params else slug
        except KeyError, IndexError:
            return slug


# The section's own callback namespace: getme:sec:diagnostics:<action>.
_CB = "getme:sec:diagnostics:"
_CB_REPROBE = f"{_CB}reprobe"

# The eight managed commands the bot SHOULD expose per locale (config-drift audit #6). Mirrors the count the
# panel's own managed set registers; kept as an int so this section never re-derives the panel's private tuple.
_EXPECTED_COMMAND_COUNT = 8


# ─────────────────────────────── probes (each degrades gracefully) ───────────────────────────────


def _probe_pool() -> dict[str, Any]:
    """#1 MTProto pool + storage-channel snapshot from the REAL synchronous ``telegram.telegram_status`` (no
    MTProto call — it reads the pool ``is_connected`` flags + the TTL-cached storage-channel probe result).

    Degrades to an ``"unknown"`` verdict if the telegram module can't be imported (boot-without-pyrogram).
    """
    try:
        from app.infrastructure.telegram import telegram_status

        snap = telegram_status()
        return {
            "status": snap.get("status", "unknown"),
            "pool_clients": snap.get("pool_clients", 0),
            "pool_connected": snap.get("pool_connected", False),
            "storage_channel": snap.get("storage_channel", "unknown"),
            "token_configured": snap.get("token_configured", False),
        }
    except Exception:
        logger.debug("diagnostics: pool probe failed", exc_info=True)
        return {
            "status": "unknown",
            "pool_clients": 0,
            "pool_connected": False,
            "storage_channel": "unknown",
            "token_configured": False,
        }


def _probe_breakers() -> list[dict[str, Any]]:
    """#2 Circuit-breaker state for the three fragile call classes (membership / forward / messages).

    Reads ``is_open()`` on the module-level singletons plus the prometheus open/retry totals from the same
    default registry ``/metrics`` scrapes — no Telegram call. Degrades to an empty list if unavailable.
    """
    try:
        from app.infrastructure.tg_resilience import (
            _CIRCUIT_OPENS,
            _RETRIES,
            forward_breaker,
            membership_breaker,
            messages_breaker,
        )

        def _total(counter: Any, call_class: str) -> int:
            try:
                for metric in counter.collect():
                    for sample in metric.samples:
                        if sample.name.endswith("_total") and sample.labels.get("call_class") == call_class:
                            return int(sample.value)
            except Exception:
                logger.debug("diagnostics: counter read failed", exc_info=True)
            return 0

        out: list[dict[str, Any]] = []
        for breaker in (membership_breaker, forward_breaker, messages_breaker):
            cls = breaker.call_class
            out.append(
                {
                    "call_class": cls,
                    "open": bool(breaker.is_open()),
                    "opens_total": _total(_CIRCUIT_OPENS, cls),
                    "retries_total": _total(_RETRIES, cls),
                }
            )
        return out
    except Exception:
        logger.debug("diagnostics: breaker probe failed", exc_info=True)
        return []


async def _probe_entitlement_gate(bot_id: int) -> dict[str, Any]:
    """#3 Entitlement-gate LIVE resolve (⚠️ display-only, READ-ONLY — never mutates gate config).

    Reports ``entitlement_channel_id`` set/unset and, when set, does ONE live ``get_chat_member(channel, bot_id)``
    through the same ``tg_client`` the CHANNEL_GATED gate uses — confirming the gate can actually resolve. A
    disconnected client / any Telegram error degrades to ``resolve="error"`` (never raises, never changes config).
    """
    channel_id = getattr(settings, "entitlement_channel_id", 0) or 0
    result: dict[str, Any] = {
        "configured": bool(channel_id),
        "channel_id": channel_id,
        # A channel without a link cannot be joined from the gate: the viewer is asked to join a chat they cannot open.
        "url_configured": bool(settings.entitlement_channel_url),
        "resolve": "skipped",
    }
    if not channel_id:
        return result
    try:
        from app.infrastructure.telegram import tg_client

        if not getattr(tg_client, "is_connected", False):
            result["resolve"] = "disconnected"
            return result
        await tg_client.get_chat_member(channel_id, bot_id)
        result["resolve"] = "ok"
    except Exception as exc:
        # A real "not a member" (UserNotParticipant) still proves the CHANNEL resolves, so treat it as reachable.
        if type(exc).__name__ == "UserNotParticipant":
            result["resolve"] = "reachable"
        else:
            logger.debug("diagnostics: entitlement gate probe failed", exc_info=True)
            result["resolve"] = "error"
    return result


async def _probe_storage_admin(bot_id: int) -> dict[str, Any]:
    """#4 Storage-channel admin-rights self-check — the bot must still hold delete/post in the storage channel.

    One live ``get_chat_member(storage_channel, bot_id)``; OWNER holds every right implicitly, an ADMINISTRATOR is
    checked on its ``privileges.can_delete_messages`` / ``can_post_messages``. A disconnected client / any error
    degrades to ``status="unknown"`` (never raises).
    """
    channel_id = getattr(settings, "telegram_storage_channel_id", 0) or 0
    result: dict[str, Any] = {"status": "unknown", "can_delete": False, "can_post": False, "role": "?"}
    if not channel_id:
        result["status"] = "unconfigured"
        return result
    try:
        from app.infrastructure.telegram import tg_client

        if not getattr(tg_client, "is_connected", False):
            result["status"] = "disconnected"
            return result
        member = await tg_client.get_chat_member(channel_id, bot_id)
        status = getattr(member, "status", None)
        role = getattr(status, "value", str(status))
        result["role"] = role
        # OWNER (creator) implicitly holds every admin right; an ADMINISTRATOR carries explicit privileges.
        if role == "owner":
            result.update(status="ok", can_delete=True, can_post=True)
        elif role == "administrator":
            priv = getattr(member, "privileges", None)
            can_delete = bool(getattr(priv, "can_delete_messages", False))
            can_post = bool(getattr(priv, "can_post_messages", False))
            result.update(
                status="ok" if (can_delete and can_post) else "degraded",
                can_delete=can_delete,
                can_post=can_post,
            )
        else:
            # member / restricted / left / banned → not an admin: the bot cannot forward/delete files.
            result["status"] = "not_admin"
    except Exception:
        logger.debug("diagnostics: storage admin probe failed", exc_info=True)
        result["status"] = "unknown"
    return result


async def _probe_readiness() -> dict[str, str]:
    """#5 Dual-store readiness — platform store + core store as SEPARATE dependencies (ADR-004/006).

    Reuses the real ``observability.check_readiness`` (its own DB pings + telegram snapshot); we surface only the
    two store deps here (the telegram side is covered by #1). Degrades each dep to ``"unknown"`` on any error.
    """
    result = {"database": "unknown", "core_store": "unknown"}
    try:
        from app.infrastructure.observability import check_readiness

        _all_ok, deps = await check_readiness()
        result["database"] = str(deps.get("database", "unknown"))
        result["core_store"] = str(deps.get("core_store", "unknown"))
    except Exception:
        logger.debug("diagnostics: readiness probe failed", exc_info=True)
    return result


def _audit_config_drift(signals: Any) -> list[dict[str, Any]]:
    """#6 Config-drift audit — diff the LIVE signals (from the shared gather, zero new API calls) vs expected.

    Checks: ``web_base_url`` is https, the menu button resolves to ``web_app`` (Mini-App), the DM command set has
    the expected 8 commands, and the bot ``first_name``/description proxy (``me``) is present. Each returns an
    ``ok`` bool + a localized label; the caller rolls them into the ⚠️-drift verdict.
    """
    checks: list[dict[str, Any]] = []

    web_url = getattr(settings, "web_base_url", "") or ""
    checks.append({"key": "drift.web_https", "ok": web_url.startswith("https://"), "detail": web_url or "—"})

    menu = signals.get("menu")
    menu_type = getattr(getattr(menu, "type", None), "value", getattr(menu, "type", "?"))
    checks.append({"key": "drift.menu_webapp", "ok": menu_type == "web_app", "detail": str(menu_type)})

    cmd_count = len(signals.get("commands") or [])
    checks.append(
        {
            "key": "drift.commands",
            "ok": cmd_count >= _EXPECTED_COMMAND_COUNT,
            "detail": f"{cmd_count}/{_EXPECTED_COMMAND_COUNT}",
        }
    )

    return checks


def _probe_webhook(signals: Any) -> dict[str, Any]:
    """#7 Webhook deep-read + hijack flag — from the shared ``signals`` (zero new API calls).

    A hybrid bot runs long-polling (``getUpdates``), so ANY non-empty ``webhook.url`` is a security red flag (an
    attacker who set a webhook would silently siphon updates). Surfaces the full ``get_webhook_info`` detail.
    ``None`` (endpoint degraded) → ``status="unknown"``.
    """
    webhook = signals.get("webhook")
    if webhook is None:
        return {"status": "unknown", "hijacked": False}
    url = getattr(webhook, "url", "") or ""
    return {
        "status": "hijacked" if url else "polling",
        "hijacked": bool(url),
        "url": url,
        "pending": getattr(webhook, "pending_update_count", 0),
        "ip_address": getattr(webhook, "ip_address", None),
        "max_connections": getattr(webhook, "max_connections", None),
        "last_error_date": getattr(webhook, "last_error_date", None),
        "last_error_message": getattr(webhook, "last_error_message", None),
    }


# ─────────────────────────────── verdict + body rendering ───────────────────────────────


def _mark(ok: bool) -> str:
    return "✅" if ok else "❌"


def _headline(pool: dict[str, Any], webhook: dict[str, Any], drift: list[dict[str, Any]]) -> str:
    """Rolled-up 🩺 verdict: ❌ if MTProto degraded OR a webhook is set; ⚠️ on any config drift; else ✅."""
    if pool["status"] == "degraded" or webhook.get("hijacked"):
        return t("getme.diagnostics.verdict_error")
    drift_fails = [c for c in drift if not c["ok"]]
    if pool["status"] == "unknown" or drift_fails:
        return t("getme.diagnostics.verdict_warn", count=len(drift_fails) or 1)
    return t("getme.diagnostics.verdict_ok")


def _pool_line(pool: dict[str, Any]) -> str:
    status = pool["status"]
    icon = {"ok": "✅", "degraded": "❌", "disabled": "🔌", "unknown": "❓"}.get(status, "❓")
    label = (
        t(f"getme.diagnostics.pool_{status}")
        if status in ("ok", "degraded", "disabled", "unknown")
        else t("getme.diagnostics.pool_unknown")
    )
    return f"{icon} {label}"


def _storage_line(pool: dict[str, Any], admin: dict[str, Any]) -> str:
    reach = pool["storage_channel"]  # ok | error | unknown
    reach_ok = reach == "ok"
    admin_ok = admin["status"] == "ok"
    return f"{_mark(reach_ok and admin_ok)} " + t(
        "getme.diagnostics.storage",
        reach=t(f"getme.diagnostics.reach_{reach}")
        if reach in ("ok", "error", "unknown")
        else t("getme.diagnostics.reach_unknown"),
        rights=t(f"getme.diagnostics.rights_{admin['status']}")
        if admin["status"] in ("ok", "degraded", "not_admin", "disconnected", "unconfigured", "unknown")
        else t("getme.diagnostics.rights_unknown"),
    )


def _breaker_summary(breakers: list[dict[str, Any]]) -> str:
    if not breakers:
        return f"❓ {t('getme.diagnostics.breakers_unknown')}"
    open_ones = [b["call_class"] for b in breakers if b["open"]]
    if open_ones:
        return f"❌ {t('getme.diagnostics.breakers_open', names=md_escape(', '.join(open_ones)))}"
    return f"✅ {t('getme.diagnostics.breakers_closed')}"


def _gate_line(gate: dict[str, Any]) -> str:
    if not gate["configured"]:
        return f"⚪ {t('getme.diagnostics.gate_unset')}"
    resolve = gate["resolve"]  # ok | reachable | disconnected | error | skipped
    icon = "✅" if resolve in ("ok", "reachable") else "⚠️"
    label_key = (
        f"getme.diagnostics.gate_{resolve}"
        if resolve in ("ok", "reachable", "disconnected", "error", "skipped")
        else "getme.diagnostics.gate_error"
    )
    return f"{icon} {t(label_key)}"


def _readiness_line(ready: dict[str, Any]) -> str:
    db_ok = ready["database"] == "ok"
    core_ok = ready["core_store"] == "ok"
    return f"{_mark(db_ok and core_ok)} " + t(
        "getme.diagnostics.stores",
        db=t("getme.diagnostics.dep_ok") if db_ok else t("getme.diagnostics.dep_bad"),
        core=t("getme.diagnostics.dep_ok") if core_ok else t("getme.diagnostics.dep_bad"),
    )


def _webhook_line(webhook: dict[str, Any]) -> str:
    status = webhook["status"]
    if status == "hijacked":
        return f"🔒 {t('getme.diagnostics.webhook_hijacked', url=md_escape(webhook['url']))}"
    if status == "polling":
        return f"✅ {t('getme.diagnostics.webhook_polling')}"
    return f"❓ {t('getme.diagnostics.webhook_unknown')}"


def _raw_blockquote(
    pool: dict[str, Any],
    breakers: list[dict[str, Any]],
    gate: dict[str, Any],
    admin: dict[str, Any],
    ready: dict[str, Any],
    drift: list[dict[str, Any]],
    webhook: dict[str, Any],
) -> list[str]:
    """The heavy technical detail as a contiguous ``>>> `` run → one collapsed expandable blockquote."""
    lines = [f">>> {t('getme.diagnostics.raw_title')}"]

    lines.append(
        f">>> `pool` status={pool['status']} clients={pool['pool_clients']} "
        f"connected={pool['pool_connected']} storage={pool['storage_channel']}"
    )

    for b in breakers:
        lines.append(f">>> `{b['call_class']}` open={b['open']} opens={b['opens_total']} retries={b['retries_total']}")
    if not breakers:
        lines.append(">>> `breakers` unavailable")

    lines.append(
        f">>> `entitlement_gate` configured={gate['configured']} channel={gate['channel_id']} resolve={gate['resolve']}"
        f" url_configured={gate.get('url_configured', False)}"
    )

    lines.append(
        f">>> `storage_admin` role={md_escape(str(admin['role']))} status={admin['status']} "
        f"delete={admin['can_delete']} post={admin['can_post']}"
    )

    lines.append(f">>> `stores` database={ready['database']} core_store={ready['core_store']}")

    for c in drift:
        mark = "✅" if c["ok"] else "⚠️"
        lines.append(f">>> {mark} `{c['key']}` {md_escape(str(c['detail']))}")

    if webhook.get("hijacked"):
        lines.append(f">>> 🔒 `webhook.url` {md_escape(webhook['url'])}")
        lines.append(
            f">>> `webhook` ip={md_escape(str(webhook.get('ip_address')))} "
            f"max_conn={webhook.get('max_connections')} pending={webhook.get('pending')}"
        )
        if webhook.get("last_error_message"):
            lines.append(
                f">>> `webhook.last_error` {md_escape(str(webhook['last_error_message']))} "
                f"(date={webhook.get('last_error_date')})"
            )
    else:
        lines.append(f">>> `webhook` status={webhook['status']}")

    return lines


async def render(ctx: PanelContext) -> str:
    """Diagnostics body: 🩺 headline verdict · grouped call-plane lines · one expandable raw blockquote.

    Independent LIVE probes (entitlement resolve, storage admin-rights, dual-store readiness) fan out in one
    ``asyncio.gather``; the synchronous snapshots (pool, breakers, drift, webhook) read from the module state or
    the shared ``signals`` with zero extra API calls. Every probe degrades gracefully, so the panel always renders.
    """
    signals = ctx.signals
    bot_id = int(getattr(signals.get("me"), "id", 0) or 0)

    pool = _probe_pool()
    breakers = _probe_breakers()
    drift = _audit_config_drift(signals)
    webhook = _probe_webhook(signals)

    gate, admin, ready = await asyncio.gather(
        _probe_entitlement_gate(bot_id),
        _probe_storage_admin(bot_id),
        _probe_readiness(),
    )

    groups: list[list[str]] = [
        [_headline(pool, webhook, drift)],
        [
            t("getme.diagnostics.section_callplane"),
            _pool_line(pool),
            _storage_line(pool, admin),
            _breaker_summary(breakers),
        ],
        [
            t("getme.diagnostics.section_access"),
            _gate_line(gate),
            _readiness_line(ready),
        ],
        [
            t("getme.diagnostics.section_hygiene"),
            _webhook_line(webhook),
        ],
        _raw_blockquote(pool, breakers, gate, admin, ready, drift, webhook),
    ]
    return "\n\n".join("\n".join(group) for group in groups)


async def keyboard(_ctx: PanelContext) -> InlineKeyboardMarkup:
    """One action: 🔁 force-reprobe the storage channel (bypasses the 300s TTL). The shell adds the ⬅️ back row."""
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("getme.btn.reprobe"), callback_data=_CB_REPROBE))
    return kb.as_markup()


SECTION = register(
    Section(
        id="diagnostics",
        icon="🩺",
        title_key="getme.sec.diagnostics.title",
        order=30,
        render=render,
        keyboard=keyboard,
    )
)


# ─────────────────────────────── the section's own Router (actions) ───────────────────────────────

router = Router(name="admin.section.diagnostics")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)  # DM-only, same filter as the shell
SECTION_ROUTERS.append(router)


@router.callback_query(F.data == _CB_REPROBE)
async def reprobe(callback: CallbackQuery) -> None:
    """🔁 Force a fresh storage-channel reachability probe (bypass the TTL cache), then re-render in place.

    Admin-gated (fail-closed re-check FIRST). Non-destructive (only refreshes a read cache → no confirm guard),
    but audit-logged. Degrades gracefully: if the telegram module or the probe is unavailable the re-render still
    shows the current (unknown) state rather than crashing.
    """
    from app.presentation.bot.admin.panel import audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return

    result = "ok"
    try:
        from app.infrastructure.telegram import probe_storage_channel

        status = await probe_storage_channel(force=True)
        result = str(status)
    except Exception:
        logger.debug("diagnostics: force-reprobe failed", exc_info=True)
        result = "error"

    audit(callback.from_user.id, "reprobe", storage=result)
    if await render_section_edit(callback, SECTIONS["diagnostics"]):  # False ⇒ stale panel, already toasted
        await callback.answer(t("getme.toast.reprobed"))
