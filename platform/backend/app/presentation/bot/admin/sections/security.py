"""Security section (id="security") — the console's deploy-safety & trust-boundary answer.

Answers ONE question from inside Telegram: **is this deploy production-safe?** It is LEAKLESS by construction — it
reads booleans, counts and verdicts off :func:`app.config.get_settings` (+ one live Bot-API probe for the default
admin rights) and NEVER prints a secret value. The four features it surfaces:

* **#14 Secret-presence board** — is each required secret CONFIGURED / MISSING / a known ⚠️ placeholder
  (``JWT_SECRET`` · ``STREAM_SIGNING_SECRET`` · ``ADMIN_TOKEN`` · ``TELEGRAM_API_ID`` · ``TELEGRAM_API_HASH``).
  Presence + the one known-placeholder check only.
* **#15 Config-sentinel warnings** — prod footguns: placeholder/empty ``JWT_SECRET`` in production, empty signing
  secret, empty ``ADMIN_TOKEN`` in production, and a non-``https`` ``web_base_url`` (breaks the Mini-App menu).
  Booleans only; the warning set only fires the prod-gated ones when ``environment == "production"``.
* **#16 Bot-token roster + admin trust boundary** — the ``BOT_ADMIN_IDS`` gate (⚠️ "closed to everyone" when
  empty), the acting admin highlighted, and the helper-bot-token count (each an added attack surface). Counts only.
* **#17 Default administrator rights** — what privileges the bot REQUESTS by default
  (``get_my_default_administrator_rights``), with a ⚠️ on surprisingly broad ones (delete / restrict / promote).

Read-only (no mutations → no router): a security posture is diagnosed here, not changed. The heavy per-secret /
per-right detail lives inside ONE collapsed ``>>> `` expandable blockquote so the section BODY stays one screen.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.config import get_settings
from app.presentation.bot.emoji_base import resolve_emoji_id
from app.presentation.bot.i18n import t as _t
from app.presentation.bot.markup import custom_emoji
from .base import PanelContext, Section, register

logger = logging.getLogger("tezkino.tgbot.admin")

settings = get_settings()

# The repo-known "works but insecure" JWT default (``app.config.Settings.jwt_secret``). Presence alone is not enough
# for JWT_SECRET — this exact value is the ⚠️ placeholder that would silently accept forged tokens in prod.
_JWT_PLACEHOLDER = "change-me-in-production"


def _t_slug(key: str, /, **params: object) -> str:
    """``t`` with the slug-placeholder fallback (this section's keys live in ``_i18n/security.json``, not the ``messages.ftl``).

    The real catalog (:func:`app.presentation.bot.i18n.t`) raises ``KeyError`` for a msgid absent from the uz reference ``messages.ftl``.
    A Phase-2 section authors its keys in ``sections/_i18n/<id>.json`` and the INTEGRATE phase merges them into the
    ``messages.ftl``; until then (and in this slice's tests) a ``getme.security.*`` lookup is unknown. Per the slug-placeholder
    policy we degrade a missing key to the key itself so the module always renders — never crashes the panel.
    """
    try:
        # ``key`` is positional-only in ``_t``; forward params as a keyword mapping (never as ``locale``).
        return _t(key, locale=None, **params)
    except KeyError:
        return key


# ─────────────────────────────── verdict glyphs (branded, graceful) ───────────────────────────────

# A secret's posture: ok (configured), warn (a known placeholder / prod footgun), or bad (missing). Each maps to a
# glyph the emoji base covers (✅/⚠️/❌ are all branded), so the board is scannable at a glance.
_MARK_OK = "✅"
_MARK_WARN = "⚠️"
_MARK_BAD = "❌"


def _mark(glyph: str) -> str:
    """Render a verdict glyph as a branded (premium) custom emoji when available, else the plain glyph.

    Mirrors ``overview._flag_mark``: resolve through the prioritized emoji base and emit the ``⟦emoji:…⟧`` sentinel
    the send boundary rewrites to ``<tg-emoji>``. The plain glyph is the mandatory Telegram fallback, so a
    non-premium viewer / a disabled toggle / an uncovered glyph all degrade to the plain ✅/⚠️/❌ — never blank.
    """
    if not settings.bot_use_custom_emoji:
        return glyph
    emoji_id = resolve_emoji_id(glyph)
    if not emoji_id:
        return glyph
    return custom_emoji(emoji_id, glyph)


# ─────────────────────────────── #14 secret-presence board (leakless) ───────────────────────────────

# Posture tokens for a single secret. ``PRESENT`` ⇒ configured (✅); ``PLACEHOLDER`` ⇒ present but the known
# insecure default (⚠️); ``MISSING`` ⇒ empty/unset (❌). No secret VALUE is ever carried — only this token.
_PRESENT = "present"
_PLACEHOLDER = "placeholder"
_MISSING = "missing"

_POSTURE_MARK: dict[str, str] = {_PRESENT: _MARK_OK, _PLACEHOLDER: _MARK_WARN, _MISSING: _MARK_BAD}
_POSTURE_LABEL_KEY: dict[str, str] = {
    _PRESENT: "getme.security.posture.present",
    _PLACEHOLDER: "getme.security.posture.placeholder",
    _MISSING: "getme.security.posture.missing",
}


def _jwt_posture() -> str:
    """JWT_SECRET posture — the ONE secret with a known placeholder: empty ⇒ MISSING, default value ⇒ PLACEHOLDER."""
    value = settings.jwt_secret
    if not value:
        return _MISSING
    if value == _JWT_PLACEHOLDER:
        return _PLACEHOLDER
    return _PRESENT


def _str_posture(value: str) -> str:
    """A plain string secret's posture: non-empty ⇒ PRESENT, empty ⇒ MISSING (no placeholder concept)."""
    return _PRESENT if value else _MISSING


def _int_posture(value: int) -> str:
    """An int credential's posture: any non-zero ⇒ PRESENT, 0/unset ⇒ MISSING (``telegram_api_id`` defaults 0)."""
    return _PRESENT if value else _MISSING


def _secret_postures() -> list[tuple[str, str]]:
    """Every tracked secret as ``(label_key, posture)`` — presence/placeholder ONLY, never a value.

    ``TELEGRAM_API_ID``/``HASH`` are the MTProto call-only credentials (2GB streaming path); ``JWT_SECRET`` signs the
    Mini-App session; ``STREAM_SIGNING_SECRET`` signs public stream tickets; ``ADMIN_TOKEN`` gates the admin API.
    """
    return [
        ("getme.security.secret.jwt", _jwt_posture()),
        ("getme.security.secret.stream_signing", _str_posture(settings.stream_signing_secret)),
        ("getme.security.secret.admin_token", _str_posture(settings.admin_token)),
        ("getme.security.secret.api_id", _int_posture(settings.telegram_api_id)),
        ("getme.security.secret.api_hash", _str_posture(settings.telegram_api_hash)),
    ]


def _secret_board(postures: list[tuple[str, str]]) -> list[str]:
    """The #14 presence board: one ``mark + localized name + posture label`` line per secret (leakless)."""
    lines = [f"🔒 **{_t_slug('getme.security.secrets_title')}**"]
    for label_key, posture in postures:
        mark = _mark(_POSTURE_MARK[posture])
        label = _t_slug(label_key)
        posture_label = _t_slug(_POSTURE_LABEL_KEY[posture])
        lines.append(f"{mark} {label} — {posture_label}")
    return lines


# ─────────────────────────────── #15 config-sentinel warnings (prod footguns) ───────────────────────────────


def _sentinels() -> list[str]:
    """Prod-footgun warnings (booleans only). Prod-gated ones fire only when ``environment == 'production'``.

    * placeholder/empty JWT in production — would silently accept forged tokens (mirrors ``Settings`` SEC1);
    * empty ``STREAM_SIGNING_SECRET`` — public stream tickets are unsigned (any environment);
    * empty ``ADMIN_TOKEN`` in production — the admin API gate is open;
    * ``web_base_url`` not https — the Mini-App menu button can't be set (config section falls back to default).
    """
    is_prod = settings.environment == "production"
    out: list[str] = []
    if is_prod and _jwt_posture() != _PRESENT:
        out.append(f"{_MARK_WARN} {_t_slug('getme.security.sentinel.jwt_prod')}")
    if not settings.stream_signing_secret:
        out.append(f"{_MARK_WARN} {_t_slug('getme.security.sentinel.signing_empty')}")
    if is_prod and not settings.admin_token:
        out.append(f"{_MARK_WARN} {_t_slug('getme.security.sentinel.admin_token_prod')}")
    if not settings.web_base_url.startswith("https://"):
        out.append(f"{_MARK_WARN} {_t_slug('getme.security.sentinel.web_not_https')}")
    return out


def _sentinel_block(sentinels: list[str]) -> list[str]:
    """The #15 warnings block — a title + each ⚠️ line, or a single ✅ "no footguns" line when clean."""
    if not sentinels:
        return [f"{_mark(_MARK_OK)} {_t_slug('getme.security.sentinels_clean')}"]
    return [f"**{_t_slug('getme.security.sentinels_title')}**", *sentinels]


# ─────────────────────────────── #16 admin trust boundary (counts only) ───────────────────────────────


def _admin_boundary(admin_id: int) -> list[str]:
    """The #16 gate line(s): BOT_ADMIN_IDS count (⚠️ when empty), acting admin, helper-token count. Counts only."""
    admin_ids = settings.bot_admin_ids
    lines = [f"👥 **{_t_slug('getme.security.gate_title')}**"]
    if not admin_ids:
        # Fail-closed gate wide open: with no admins, /getme is denied to EVERYONE — a deploy footgun worth flagging.
        lines.append(f"{_mark(_MARK_WARN)} {_t_slug('getme.security.gate_open')}")
    else:
        lines.append(f"{_mark(_MARK_OK)} {_t_slug('getme.security.gate_count', count=len(admin_ids))}")
        # The acting admin (trusted int id) highlighted, so the person reading the panel sees their own trust.
        lines.append(_t_slug("getme.security.gate_you", admin_id=admin_id))
    helpers = len(settings.telegram_helper_bot_tokens)
    # Each helper token is an added attack surface (a second bot identity); count only, never the token.
    helper_mark = _mark(_MARK_WARN) if helpers else _mark(_MARK_OK)
    lines.append(f"{helper_mark} {_t_slug('getme.security.helper_tokens', count=helpers)}")
    return lines


# ─────────────────────────────── #17 default administrator rights (live probe) ───────────────────────────────

# The privilege fields that are "surprisingly broad" for a DM funnel bot — a ⚠️ when the bot REQUESTS them by
# default. These are the ones that grant real power over a chat (delete/restrict/promote members, etc.).
_BROAD_RIGHTS: tuple[str, ...] = (
    "can_delete_messages",
    "can_restrict_members",
    "can_promote_members",
    "can_post_messages",
)

# `can_manage_chat` is deliberately NOT in the list above. Telegram forces it on for every administrator:
# calling setMyDefaultAdministratorRights with `can_manage_chat: false` returns it as `true` (verified against
# the live Bot API, 2026-07-20). Flagging it therefore produced a ⚠️ that NO configuration could ever clear,
# and a permanent warning is worse than none — it teaches the reader to ignore this whole section. The rights
# that remain flagged are the ones an operator can actually revoke.


async def _default_rights(bot: Any) -> tuple[str, list[str]] | None:
    """Probe ``get_my_default_administrator_rights`` → (status, granted-right-names). ``None`` ⇒ probe failed.

    Degrades gracefully: any error (Bot-API down, method unsupported) logs at debug and returns ``None`` so the
    section renders an "unavailable" line and never blanks/crashes the panel. ``status`` is ``"none"`` when the bot
    requests NO default rights (the safe default), else ``"set"`` with the list of requested privilege field names.
    """
    try:
        rights = await bot.get_my_default_administrator_rights()
    except Exception:
        logger.debug("getme: get_my_default_administrator_rights failed", exc_info=True)
        return None
    if rights is None:
        return "none", []
    granted = [name for name in _RIGHT_FIELDS if bool(getattr(rights, name, False))]
    return ("set" if granted else "none"), granted


# Every ChatAdministratorRights privilege field, in a stable display order for the collapsed detail blockquote.
_RIGHT_FIELDS: tuple[str, ...] = (
    "is_anonymous",
    "can_manage_chat",
    "can_delete_messages",
    "can_manage_video_chats",
    "can_restrict_members",
    "can_promote_members",
    "can_change_info",
    "can_invite_users",
    "can_post_messages",
    "can_edit_messages",
    "can_pin_messages",
    "can_manage_topics",
)


def _rights_block(probe: tuple[str, list[str]] | None) -> list[str]:
    """The #17 summary line: no default rights (✅), N requested (⚠️ if broad), or unavailable (probe failed)."""
    if probe is None:
        return [f"🛠 {_t_slug('getme.security.rights_unavailable')}"]
    status, granted = probe
    if status == "none":
        return [f"{_mark(_MARK_OK)} {_t_slug('getme.security.rights_none')}"]
    broad = [name for name in granted if name in _BROAD_RIGHTS]
    mark = _mark(_MARK_WARN) if broad else _mark(_MARK_OK)
    return [f"{mark} {_t_slug('getme.security.rights_set', count=len(granted))}"]


# ─────────────────────────────── collapsed technical detail (>>> blockquote) ───────────────────────────────


def _detail_blockquote(
    postures: list[tuple[str, str]],
    sentinels: list[str],
    probe: tuple[str, list[str]] | None,
) -> list[str]:
    """The heavy per-secret / per-right detail as ``>>> `` marker lines → ONE collapsed expandable blockquote.

    Keeps the BODY one screen: the raw secret field names (``JWT_SECRET`` etc.) with their posture token, the full
    default-rights breakdown (every field ✅/❌ granted), and the raw sentinel count. All literal / trusted values —
    still LEAKLESS (field names + posture tokens + booleans, never a secret value).
    """
    lines = [f">>> {_t_slug('getme.security.detail_title')}"]
    # Raw secret field names + posture (leakless).
    for raw_name, posture in zip(_RAW_SECRET_NAMES, postures, strict=True):
        glyph = _POSTURE_MARK[posture[1]]
        lines.append(f">>> {glyph} `{raw_name}` — {posture[1]}")
    # Environment (drives the prod-gated sentinels) + the raw sentinel count.
    lines.append(f">>> {_t_slug('getme.security.detail_env', env=settings.environment)}")
    lines.append(f">>> {_t_slug('getme.security.detail_sentinel_count', count=len(sentinels))}")
    # Full default-admin-rights breakdown, or an unavailable marker.
    if probe is None:
        lines.append(f">>> {_t_slug('getme.security.detail_rights_unavailable')}")
    else:
        # Header is REQUIRED: these flags are the bot's *requested* default rights template
        # (get_my_default_administrator_rights), not what any chat actually granted it. Without a
        # label the bare ✅/❌ list reads as a live channel grant — it has already misled a reader.
        lines.append(f">>> {_t_slug('getme.security.detail_rights_header')}")
        _status, granted = probe
        granted_set = set(granted)
        for field in _RIGHT_FIELDS:
            glyph = "✅" if field in granted_set else "❌"
            lines.append(f">>> {glyph} `{field}`")
    return lines


# The RAW settings field names shown in the collapsed detail, paired positionally with ``_secret_postures()``.
_RAW_SECRET_NAMES: tuple[str, ...] = (
    "JWT_SECRET",
    "STREAM_SIGNING_SECRET",
    "ADMIN_TOKEN",
    "TELEGRAM_API_ID",
    "TELEGRAM_API_HASH",
)


# ─────────────────────────────── headline verdict ───────────────────────────────


def _headline(postures: list[tuple[str, str]], sentinels: list[str]) -> str:
    """🛡 the rolled-up "deploy safe?" verdict: ❌ any missing secret, ⚠️ any sentinel/placeholder, else ✅.

    ❌ dominates (a MISSING required secret is a hard stop). Else ⚠️ when there is any prod footgun or a placeholder
    secret. Else ✅ — the deploy looks production-safe from what the panel can see. Scannable one-liner, first thing
    the admin reads.
    """
    postures_only = [p for _k, p in postures]
    if _MISSING in postures_only:
        return f"🛡 {_t_slug('getme.security.headline_bad')}"
    if sentinels or _PLACEHOLDER in postures_only:
        return f"🛡 {_t_slug('getme.security.headline_warn')}"
    return f"🛡 {_t_slug('getme.security.headline_ok')}"


# ─────────────────────────────── render ───────────────────────────────


async def render(ctx: PanelContext) -> str:
    """Security body: headline verdict · secret board · sentinels · admin boundary · default rights · raw detail.

    Author markup-dialect (``**bold**`` / `` `code` `` / ``>>> `` blockquote / emoji glyphs); the send boundary
    brands emoji + converts markup. The default-rights probe is the ONLY live fetch (all other inputs are settings),
    run concurrently-safe via :func:`asyncio.gather` so it stays cheap; it degrades to an "unavailable" line on any
    error. LEAKLESS: every line is a boolean / count / verdict — no secret value is ever interpolated.
    """
    (probe,) = await asyncio.gather(_default_rights(ctx.bot))
    postures = _secret_postures()
    sentinels = _sentinels()

    blocks: list[list[str]] = [
        [_headline(postures, sentinels)],
        _secret_board(postures),
        _sentinel_block(sentinels),
        _admin_boundary(ctx.admin_id),
        _rights_block(probe),
        _detail_blockquote(postures, sentinels, probe),
    ]
    return "\n\n".join("\n".join(block) for block in blocks)


SECTION = register(Section(id="security", icon="🛡", title_key="getme.sec.security.title", order=50, render=render))
