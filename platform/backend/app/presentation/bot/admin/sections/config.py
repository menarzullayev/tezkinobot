"""Config section (id="config") — the reference for a section WITH actions (owns a Router + callbacks).

Phase-1 shipped 📝 set-commands (``getme:sec:config:setcmds``) and 🎬 set-Mini-App-menu (``getme:sec:config:setmenu``).
Phase-2 grows it into the console's configuration hub (features #8/#22/#23/#24):

* **#8 Webhook queue reset** (``…:whreset`` → confirm ``…:whreset:confirm``): ``delete_webhook(drop_pending_updates=True)``
  to reclaim a stuck update backlog. Confirm-guarded (destructive: it drops queued updates), audited, and it WARNS
  when an intentional webhook ``url`` is set (clearing empties the queue but does not disable the webhook).
* **#22 Public profile** (``…:setprofile``): ``set_my_name`` / ``set_my_description`` / ``set_my_short_description``
  per-locale from ``getme.config.profile.*`` (author defaults — PO-editable brand copy; the MECHANISM is technical
  & reversible). The body reads them back with a ⚠️ when empty.
* **#23 Menu-button presets** (``…:menulib`` / ``…:menucinema`` / ``…:menureset``): point the WebApp menu button at
  the library Mini App / Cinema SPA / reset-to-default, scoped to the acting admin's chat (bug-2 round-trip).
* **#24 Live-surface deep-links** (a keyboard row of URL buttons): Cinema SPA · library Mini App · API ``/readyz``,
  all config-driven (no action, no mutation).

The pattern here — a section Router, the ``getme:sec:<id>:<action>`` callback convention, the fail-closed re-check,
the shared mutation helpers + audit + in-place re-render, and a two-step confirm for a destructive action — is what
every action-owning section copies.
"""

from __future__ import annotations

from typing import Any

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonDefault,
    MenuButtonWebApp,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.config import get_settings
from app.presentation.bot.i18n import ordered_locales
from app.presentation.bot.i18n import t as _t_real
from app.presentation.bot.markup import md_escape
from .base import SECTION_ROUTERS, PanelContext, Section, register

settings = get_settings()


# ─────────────────────────────── i18n slug-safety (this section's Phase-2 keys ship in _i18n/config.json) ─────────
#
# The Phase-1 keys (``getme.sec.config.title``, ``getme.btn.set_commands``, ``getme.toast.commands_set`` …) already
# live in the ``messages.ftl``; the Phase-2 keys (``getme.config.*`` + the new ``getme.btn.*`` / ``getme.toast.*``) are
# authored in ``_i18n/config.json`` and merged into the ``messages.ftl`` by the integrate phase. Until then a lookup of a
# not-yet-merged key would ``KeyError``; :func:`t` degrades it to its trailing slug segment (the slug-placeholder
# policy) so the section always renders — in tests before wiring and never crashing the live panel.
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


# The section's own callback namespace: ``getme:sec:config:<action>`` (convention for every action-owning section).
_CB = "getme:sec:config:"
_CB_SETCMDS = f"{_CB}setcmds"
_CB_SETMENU = f"{_CB}setmenu"
_CB_WHRESET = f"{_CB}whreset"
_CB_WHRESET_CONFIRM = f"{_CB}whreset:confirm"
_CB_SETPROFILE = f"{_CB}setprofile"
_CB_MENU_LIB = f"{_CB}menulib"
_CB_MENU_CINEMA = f"{_CB}menucinema"
_CB_MENU_RESET = f"{_CB}menureset"
_CB_WHCANCEL = f"{_CB}whcancel"

# A distinct sentinel so a FAILED profile probe (unknown) is not mistaken for an EMPTY value (⚠️): the read-back line
# then shows the localized "unknown" word rather than the ⚠️-empty marker. Un-forgeable from a real profile string.
_PROBE_UNKNOWN = "\x00unknown"


# ─────────────────────────────── body helpers ───────────────────────────────


def _webhook_line(signals: Any) -> str:
    """A ✅/⚠️ line on the webhook update-queue depth (the #8 reset target). Degrades to unknown on a null probe."""
    webhook = signals["webhook"]
    if webhook is None:
        return t("getme.config.profile.unknown")
    pending = int(getattr(webhook, "pending_update_count", 0) or 0)
    if pending > 0:
        return t("getme.config.summary.webhook_backlog", pending=pending)
    return t("getme.config.summary.webhook_clear")


def _profile_line(key: str, value: str) -> str:
    """One profile read-back line: a real value (md-escaped), a ⚠️ marker when empty, or the "unknown" word on a
    failed probe — so a blank line never appears and an unavailable probe is distinguishable from a genuinely-empty
    field."""
    if value == _PROBE_UNKNOWN:
        shown = t("getme.config.profile.unknown")
    elif value:
        shown = md_escape(value)
    else:
        # The ⚠️ empty-field flag (#22) lives in the i18n string ``getme.config.profile.empty`` ("⚠️ bo'sh"), branded
        # at the send boundary once the key is merged (integrate phase). Never a blank value.
        shown = t("getme.config.profile.empty")
    return t(key, value=shown)


async def _profile_block(bot: Any) -> list[str]:
    """Read back the public profile (name / description / short description) — each probe degrades independently.

    ``get_my_name`` / ``get_my_description`` / ``get_my_short_description`` are read at the DEFAULT (no language)
    scope, which is what a fresh DM viewer sees. A failing probe degrades to an "unknown" line (logged at debug),
    never crashing or blanking the section.
    """
    import asyncio
    import logging

    logger = logging.getLogger("tezkino.tgbot.admin")

    async def _safe(method: str, attr: str) -> str:
        # The attribute access + the call both sit inside the guard so a bot missing the method (or any transport
        # error) degrades to the "unknown" line — never crashing or blanking the panel.
        try:
            result = await getattr(bot, method)()
            return getattr(result, attr, "") or ""
        except Exception:
            logger.debug("getme config: profile probe %s failed", attr, exc_info=True)
            return _PROBE_UNKNOWN

    name_v, desc_v, short_v = await asyncio.gather(
        _safe("get_my_name", "name"),
        _safe("get_my_description", "description"),
        _safe("get_my_short_description", "short_description"),
    )
    return [
        t("getme.config.profile.title"),
        _profile_line("getme.config.profile.name_line", name_v),
        _profile_line("getme.config.profile.desc_line", desc_v),
        _profile_line("getme.config.profile.short_line", short_v),
    ]


async def render(ctx: PanelContext) -> str:
    """Config body: a headline summary (commands · menu · webhook queue) + the public-profile read-back.

    Author markup-dialect (``**bold**`` / `` `code` `` / ``>>> `` blockquote / emoji glyphs); the send boundary
    brands emoji + converts markup. The commands count + menu label come from the shared ``signals`` (no re-fetch);
    the profile block is a section-specific read (cheap, degrades per-probe). The heavy read-back sits inside a ``>>>``
    expandable blockquote so the body stays one screen.
    """
    signals = ctx.signals
    verdict = _webhook_line(signals)
    summary = [
        f"**{t('getme.config.summary.title')}**",
        t("getme.config.summary.commands", count=len(signals["commands"])),
        t("getme.config.summary.menu", menu=_menu_label(signals)),
        verdict,
    ]

    profile = await _profile_block(ctx.bot)
    # The profile read-back is the heavy/raw detail → collapse it into ONE expandable blockquote.
    profile_quote = [f">>> {line}" for line in profile]

    return "\n\n".join(["\n".join(summary), "\n".join(profile_quote)])


# The menu-button type as its clean Bot-API string, mirrored from the overview section (kept local to avoid importing
# a sibling section). ``get_chat_menu_button`` returns a ``MenuButton`` whose ``.type`` is a StrEnum; take ``.value``.
def _menu_label(signals: Any) -> str:
    raw = getattr(signals["menu"], "type", "?")
    return getattr(raw, "value", raw)


# ─────────────────────────────── keyboard ───────────────────────────────


async def keyboard(_ctx: PanelContext) -> InlineKeyboardMarkup:
    """The config action buttons, grouped + compact; the shell appends the ⬅️ back row.

    Rows: (1) 📝 set-commands · 🎬 set-menu — the Phase-1 mutations; (2) 🌐 set-profile · 🧹 webhook reset;
    (3) 🎬 menu→Cinema · 📚 menu→Library · 🗑 menu→default — the #23 preset picker; (4) the #24 live-surface
    deep-links (URL buttons, config-driven — a URL is omitted when its setting is empty, never a dead button).
    """
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("getme.btn.set_commands"), callback_data=_CB_SETCMDS),
        InlineKeyboardButton(text=t("getme.btn.set_menu"), callback_data=_CB_SETMENU),
    )
    kb.row(
        InlineKeyboardButton(text=t("getme.btn.set_profile"), callback_data=_CB_SETPROFILE),
        InlineKeyboardButton(text=t("getme.btn.webhook_reset"), callback_data=_CB_WHRESET),
    )
    # #23 preset picker — point the WebApp menu button at each live surface (or reset to default).
    kb.row(
        InlineKeyboardButton(text=t("getme.btn.menu_cinema"), callback_data=_CB_MENU_CINEMA),
        InlineKeyboardButton(text=t("getme.btn.menu_library"), callback_data=_CB_MENU_LIB),
        InlineKeyboardButton(text=t("getme.btn.menu_reset"), callback_data=_CB_MENU_RESET),
    )
    # #24 live-surface deep-links — URL buttons to the real front doors (config-driven; omit an empty URL).
    link_row = _deeplink_buttons()
    if link_row:
        kb.row(*link_row)
    return kb.as_markup()


def _deeplink_buttons() -> list[InlineKeyboardButton]:
    """The #24 URL buttons to the real front doors — only for URLs that are actually configured (no dead buttons).

    Cinema SPA (``cinema_base_url``) · library Mini App (``web_base_url``) · API ``/readyz`` (``api_base_url`` +
    ``/readyz``). A URL button needs an http(s) URL; an empty/blank setting is skipped so the row never renders a
    button that would fail Telegram's URL validation.
    """
    buttons: list[InlineKeyboardButton] = []
    for key, base, path in (
        ("getme.btn.link_cinema", settings.cinema_base_url, ""),
        ("getme.btn.link_library", settings.web_base_url, ""),
        ("getme.btn.link_readyz", settings.api_base_url, "/readyz"),
    ):
        url = _http_url(base, path)
        if url:
            buttons.append(InlineKeyboardButton(text=t(key), url=url))
    return buttons


def _http_url(base: str, path: str) -> str | None:
    """Compose ``base`` + ``path`` into a valid http(s) URL, or ``None`` when ``base`` is empty / not http(s)."""
    base = (base or "").strip()
    if not base.startswith(("http://", "https://")):
        return None
    return base.rstrip("/") + path


SECTION = register(
    Section(
        id="config",
        icon="⚙️",
        title_key="getme.sec.config.title",
        order=20,
        render=render,
        keyboard=keyboard,
    )
)


# ─────────────────────────────── the section's own Router (actions) ───────────────────────────────

router = Router(name="admin.section.config")
# Same private-chat filter as the shell router (the bot is a DM funnel; a stale keyboard's tap must still be scoped).
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
# Self-register the router so the dispatcher wiring includes it (before the terminal fallback router).
SECTION_ROUTERS.append(router)


@router.callback_query(F.data == _CB_SETCMDS)
async def set_commands(callback: CallbackQuery) -> None:
    """📝 Register the localized command set per language, then re-render the section. Admin-gated (fail-closed)."""
    # Imported here (not at module top) to avoid an import cycle: panel imports the sections package, which imports
    # this module — deferring the panel import to call time breaks the cycle cleanly.
    from app.presentation.bot.admin.panel import apply_commands, audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    count = await apply_commands(bot)
    audit(callback.from_user.id, "setcmds", count=count)
    if await render_section_edit(callback, SECTIONS["config"]):  # False ⇒ stale panel, already toasted
        await callback.answer(t("getme.toast.commands_set"))


@router.callback_query(F.data == _CB_SETMENU)
async def set_menu(callback: CallbackQuery) -> None:
    """🎬 Set the Mini-App menu button (WebApp when https, else default), then re-render. Admin-gated (fail-closed)."""
    from app.presentation.bot.admin.panel import apply_menu, audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    set_webapp = await apply_menu(bot, callback.from_user.id)
    audit(callback.from_user.id, "setmenu", menu="web_app" if set_webapp else "default")
    if not await render_section_edit(callback, SECTIONS["config"]):  # False ⇒ stale panel, already toasted
        return
    await callback.answer(
        t("getme.toast.menu_set") if set_webapp else t("getme.toast.menu_needs_https"),
        show_alert=not set_webapp,
    )


# ─────────────────────────────── #22 public profile ───────────────────────────────


@router.callback_query(F.data == _CB_SETPROFILE)
async def set_profile(callback: CallbackQuery) -> None:
    """⚠️PO-strings: set the bot's public name + description + short description per-locale, then re-render.

    The MECHANISM is technical & reversible (a Bot-API write), but the STRINGS are brand copy authored as sensible
    defaults from ``getme.config.profile.*`` — PO can edit them later without touching code. Admin-gated (fail-closed),
    audited. Per-locale writes run concurrently. A failing write is swallowed per-call so one bad locale never aborts
    the batch or blanks the panel.
    """
    import asyncio
    import logging

    from app.presentation.bot.admin.panel import audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    logger = logging.getLogger("tezkino.tgbot.admin")

    async def _set_for(locale: str) -> None:
        try:
            await asyncio.gather(
                bot.set_my_name(name=t("getme.config.profile.name", locale=locale), language_code=locale),
                bot.set_my_description(
                    description=t("getme.config.profile.description", locale=locale), language_code=locale
                ),
                bot.set_my_short_description(
                    short_description=t("getme.config.profile.short_description", locale=locale), language_code=locale
                ),
            )
        except Exception:
            logger.warning("getme config: set_profile failed for locale %s", locale, exc_info=True)

    locales = ordered_locales()
    await asyncio.gather(*(_set_for(loc) for loc in locales))
    audit(callback.from_user.id, "setprofile", locales=",".join(locales))
    if await render_section_edit(callback, SECTIONS["config"]):  # False ⇒ stale panel, already toasted
        await callback.answer(t("getme.toast.profile_set"))


# ─────────────────────────────── #23 menu-button presets ───────────────────────────────


async def _set_menu_url(bot: Any, admin_id: int, url: str, label_key: str) -> bool:
    """Point the WebApp menu button (scoped to ``admin_id``'s chat — bug-2 round-trip) at ``url``.

    Returns True when the WebApp button was set, False when ``url`` is not https (Telegram rejects a non-https WebApp)
    → the caller toasts an https-required warning. Scoping the SET to the admin's chat matches the scoped READ in the
    shell's gather so the change round-trips (a global-default WebApp write reports back as the ``commands`` fallback).
    """
    if not url.startswith("https://"):
        return False
    await bot.set_chat_menu_button(
        chat_id=admin_id,
        menu_button=MenuButtonWebApp(text=t(label_key), web_app=WebAppInfo(url=url)),
    )
    return True


async def _menu_preset(callback: CallbackQuery, url: str, label_key: str, ok_toast: str, audit_target: str) -> None:
    """Shared handler for the #23 preset picker: set the WebApp menu to ``url``, audit, re-render. Admin-gated."""
    from app.presentation.bot.admin.panel import audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    ok = await _set_menu_url(bot, callback.from_user.id, url, label_key)
    audit(callback.from_user.id, "menupreset", target=audit_target if ok else "rejected_not_https")
    if not await render_section_edit(callback, SECTIONS["config"]):  # False ⇒ stale panel, already toasted
        return
    await callback.answer(t(ok_toast) if ok else t("getme.toast.menu_needs_https"), show_alert=not ok)


@router.callback_query(F.data == _CB_MENU_CINEMA)
async def menu_cinema(callback: CallbackQuery) -> None:
    """🎬 Point the WebApp menu button at the Cinema SPA (``cinema_base_url``). Admin-gated (fail-closed)."""
    await _menu_preset(
        callback, settings.cinema_base_url, "getme.btn.menu_cinema", "getme.toast.menu_cinema_set", "cinema"
    )


@router.callback_query(F.data == _CB_MENU_LIB)
async def menu_library(callback: CallbackQuery) -> None:
    """📚 Point the WebApp menu button at the library Mini App (``web_base_url``). Admin-gated (fail-closed)."""
    await _menu_preset(
        callback, settings.web_base_url, "getme.btn.menu_library", "getme.toast.menu_library_set", "library"
    )


@router.callback_query(F.data == _CB_MENU_RESET)
async def menu_reset(callback: CallbackQuery) -> None:
    """🗑 Reset the WebApp menu button back to the Telegram default (scoped to the admin's chat). Admin-gated."""
    from app.presentation.bot.admin.panel import audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    await bot.set_chat_menu_button(chat_id=callback.from_user.id, menu_button=MenuButtonDefault())
    audit(callback.from_user.id, "menupreset", target="default")
    if await render_section_edit(callback, SECTIONS["config"]):  # False ⇒ stale panel, already toasted
        await callback.answer(t("getme.toast.menu_reset"))


# ─────────────────────────────── #8 webhook queue reset (destructive → confirm-guarded) ───────────────────────────


def _webhook_confirm_keyboard() -> InlineKeyboardMarkup:
    """The two-step confirm keyboard for the destructive webhook-queue reset (✅ confirm · ↩️ cancel)."""
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text=t("getme.btn.confirm"), callback_data=_CB_WHRESET_CONFIRM),
        InlineKeyboardButton(text=t("getme.btn.cancel"), callback_data=_CB_WHCANCEL),
    )
    return kb.as_markup()


@router.callback_query(F.data == _CB_WHRESET)
async def webhook_reset_prompt(callback: CallbackQuery) -> None:
    """🧹 Step 1 of the webhook-queue reset: show the pending count + a WARN if a webhook url is set, then confirm.

    Destructive (it drops queued updates), so it is a two-step confirm — this step only PROMPTS (no mutation). It
    re-reads the webhook info to show the current backlog; when there is nothing queued it short-circuits with a
    "nothing to do" toast (no confirm dialog for a no-op). Admin-gated (fail-closed).
    """
    import logging

    from app.presentation.bot.admin.panel import is_bot_admin

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    logger = logging.getLogger("tezkino.tgbot.admin")
    try:
        info = await bot.get_webhook_info()
    except Exception:
        logger.debug("getme config: webhook probe failed", exc_info=True)
        await callback.answer(t("getme.config.profile.unknown"), show_alert=True)
        return

    pending = int(getattr(info, "pending_update_count", 0) or 0)
    url = getattr(info, "url", "") or ""
    if pending == 0 and not url:
        await callback.answer(t("getme.config.webhook.nothing"), show_alert=True)
        return

    # Build the confirm prompt: the count + a ⚠️ line when an INTENTIONAL webhook url is set (clearing the queue does
    # not disable it — the admin should know they are only emptying the backlog, not removing the webhook).
    lines = [t("getme.config.webhook.confirm", pending=pending)]
    if url:
        lines.append(t("getme.config.webhook.confirm_url_set", url=md_escape(url)))
    text = "⚙️ **{title}**\n\n{body}".format(title=t("getme.sec.config.title"), body="\n\n".join(lines))

    from app.presentation.bot.admin.panel import _edit_in_place  # deferred: the shared crash-guard edit primitive

    await _edit_in_place(callback, text, _webhook_confirm_keyboard())
    await callback.answer()


@router.callback_query(F.data == _CB_WHCANCEL)
async def webhook_reset_cancel(callback: CallbackQuery) -> None:
    """↩️ Cancel the webhook-queue reset — re-render the config section unchanged. Admin-gated (fail-closed)."""
    from app.presentation.bot.admin.panel import is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    if await render_section_edit(callback, SECTIONS["config"]):
        await callback.answer(t("getme.toast.cancelled"))


@router.callback_query(F.data == _CB_WHRESET_CONFIRM)
async def webhook_reset_confirm(callback: CallbackQuery) -> None:
    """🧹 Step 2 (confirmed): ``delete_webhook(drop_pending_updates=True)`` to reclaim the backlog. Admin-gated.

    Re-checks the admin gate (a stale confirm keyboard on a demoted admin must do nothing), performs the drop, audits
    the mutation, and re-renders the config section — where the webhook line now reads ✅ (queue empty). A Bot-API
    failure degrades to a toast, never crashes.
    """
    import logging

    from app.presentation.bot.admin.panel import audit, is_bot_admin, render_section_edit
    from app.presentation.bot.admin.sections import SECTIONS

    if not is_bot_admin(callback.from_user.id):
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None  # always bound while a handler is running
    logger = logging.getLogger("tezkino.tgbot.admin")
    try:
        await bot.delete_webhook(drop_pending_updates=True)
    except Exception:
        logger.warning("getme config: delete_webhook failed", exc_info=True)
        await callback.answer(t("getme.config.profile.unknown"), show_alert=True)
        return
    audit(callback.from_user.id, "whreset", dropped="pending")
    if await render_section_edit(callback, SECTIONS["config"]):  # re-render: webhook line now ✅ empty
        await callback.answer(t("getme.toast.webhook_cleared"))
