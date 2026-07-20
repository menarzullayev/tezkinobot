"""`/start` onboarding — three segments (ADR-022).

`/start` is the one screen every acquisition channel terminates on: a reel viewer, a promo-code visitor and
the operator all arrive here. Before this module it served ONE static File Manager screen — "this is your
personal media library, upload files here" — with no cinema button and no mention of the channel gate, while
the product it fronts is a gated cinema of 9277 titles (ADR-020/021). That is a leak at the very top of the
funnel, which is what this fixes.

Segments:
  * **cold** (first contact) — what Tezkino IS, the cinema entry, and the channel gate explained UP FRONT so
    the viewer meets it prepared instead of being surprised by a 403 later.
  * **returning** — short. Repeating the full tutorial to someone who has already read it is noise.
  * **admin** — either of the above plus one console row. Rendered per-viewer in a private chat, so it leaks
    nothing to anyone else; `is_bot_admin` stays fail-closed on an empty BOT_ADMIN_IDS.

This module owns the segment → (text, keyboard) mapping ONLY. The segment SIGNAL comes from
`bot_common.resolve_user`, and `funnel.py` merely binds the result onto aiogram — that module's own contract
(`funnel.py:6-7`) says DB rules do not live there.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..config import get_settings
from .admin.panel import is_bot_admin
from .i18n import t
from .keyboards import web_entry_button

settings = get_settings()


def _cinema_button(text: str) -> InlineKeyboardButton | None:
    """Cinema entry. Telegram only accepts a WebApp URL over HTTPS, so an http:// dev host degrades to a
    plain URL button rather than crashing the whole keyboard (same rule as `keyboards.web_entry_button`)."""
    url = (settings.cinema_base_url or "").strip()
    if not url:
        return None
    if url.startswith("https://"):
        from aiogram.types import WebAppInfo

        return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))
    return InlineKeyboardButton(text=text, url=url)


async def build(telegram_id: int, *, is_new: bool) -> tuple[str, InlineKeyboardMarkup]:
    """Return the (text, keyboard) for this viewer's segment."""
    kb = InlineKeyboardBuilder()

    # Primary CTA is the cinema for everyone — it is what the product is now.
    cinema = _cinema_button(t("btn.open_cinema"))
    if cinema is not None:
        kb.row(cinema)

    if is_new:
        # Cold: the channel gate is stated before it is hit, so the first 403 is expected rather than a wall.
        text = t("start.cold", channel=settings.entitlement_channel_url or "@tezkinotop")
    else:
        text = t("start.returning")

    # File Manager is a real feature but no longer the headline — demoted to a secondary row.
    kb.row(await web_entry_button(telegram_id, t("btn.my_library")))

    if is_bot_admin(telegram_id):
        kb.row(InlineKeyboardButton(text=t("btn.admin_console"), callback_data="getme:nav:home"))
        text = f"{text}\n\n{t('start.admin_note')}"

    return text, kb.as_markup()
