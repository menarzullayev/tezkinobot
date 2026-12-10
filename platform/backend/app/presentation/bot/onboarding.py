"""`/start` — the first screen (ADR-022 segments, rebuilt to ADR-023 #1/#11/#13/#14/#20).

`/start` is where every acquisition channel terminates: a reel viewer, a promo-code visitor and the operator
all arrive here. ADR-022 replaced a File Manager screen with three segments. ADR-023 then re-decided what the
screen is FOR, and the answer changed its shape:

* **#1 — the job is to get them watching**, not to explain the product. A reel viewer arrives with a specific
  intent ("that film"), not a question ("what is this bot?"). Copy is short; the cinema is the first thing
  they can press.
* **#13 — the Mini App is the primary CTA.** It is the one thing the ten Uzbek competitors captured on
  2026-07-20 cannot match: only two have any WebApp at all, and one of those passes an unsigned user_id.
* **#11 — greet by name.** Four competitors do; it costs nothing and Telegram already gives us the name.
* **#14 — inline AND a persistent menu.** Inline for contextual actions, a reply keyboard for navigation, so
  finding "search" again never means scrolling back through the chat.
* **#20 — real headline figures.** Catalogue size is the honest, verifiable number where Tezkino is far ahead;
  it renders only when the probe actually produced one (see `stats`).

Segments stay: **cold** gets the gate explained up front so the first 403 is expected rather than a wall;
**returning** gets a short line; **admin** gets one extra console row, rendered per-viewer in a private chat,
with `is_bot_admin` fail-closed on an empty allow-list.

This module owns segment → (text, keyboards) ONLY. The segment SIGNAL is `identity_auth.infrastructure.users.resolve_user`, and
`funnel.py` binds the result onto aiogram — DB rules live in neither (ADR-003).
"""

from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.config import get_settings
from . import stats
from .admin.panel import is_bot_admin
from .i18n import t
from .keyboards import web_entry_button

settings = get_settings()

# Below this the viewer count is left off: "3 viewers" is an argument against joining, not for it.
_VIEWERS_FLOOR = 500


def _cinema_url() -> str:
    return (settings.cinema_base_url or "").strip()


def _cinema_button(text: str, *, path: str = "") -> InlineKeyboardButton | None:
    """Cinema entry. Telegram only accepts a WebApp URL over HTTPS, so an http:// dev host degrades to a plain
    URL button rather than crashing the whole keyboard (same rule as `keyboards.web_entry_button`)."""
    base = _cinema_url()
    if not base:
        return None
    url = f"{base.rstrip('/')}/{path.lstrip('/')}" if path else base
    if url.startswith("https://"):
        return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))
    return InlineKeyboardButton(text=text, url=url)


def menu_keyboard() -> ReplyKeyboardMarkup:
    """The persistent navigation bar (ADR-023 #14).

    Deliberately three buttons. A reply keyboard occupies the screen permanently, so every row costs attention
    on every message forever; @Tarixiy_Filmbot ships four and it already crowds a phone.

    The cinema is a WebApp button, which opens the Mini App WITHOUT sending a message. The other two DO send
    their label as text — which is why `discovery` recognises those labels in every locale ahead of its search
    catch-all, or pressing "Qidirish" would search for the word "Qidirish".
    """
    url = _cinema_url()
    rows: list[list[KeyboardButton]] = []
    if url.startswith("https://"):
        rows.append([KeyboardButton(text=t("menu.cinema"), web_app=WebAppInfo(url=url))])
    rows.append([KeyboardButton(text=t("menu.search")), KeyboardButton(text=t("menu.help"))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)


def _headline_line(figures: stats.Headline) -> str:
    """The social-proof line, or an empty string.

    Absent beats wrong: a failed probe renders nothing rather than "0 films", which would read as an empty
    catalogue on the one screen where the catalogue is the whole argument.
    """
    if not figures.titles:
        return ""
    titles = f"{figures.titles:,}".replace(",", " ")
    # ADR-023 #20 asked for catalogue size AND viewer count. The viewer count only earns its place once it is
    # flattering: on a young product a small number argues against joining, which is the opposite of social
    # proof. Below the floor the line degrades to the catalogue figure alone — still true, just less of it.
    if figures.viewers and figures.viewers >= _VIEWERS_FLOOR:
        return t("start.headline_full", titles=titles, viewers=f"{figures.viewers:,}".replace(",", " "))
    return t("start.headline", titles=titles)


async def build(telegram_id: int, *, is_new: bool, name: str | None = None) -> tuple[str, InlineKeyboardMarkup]:
    """Return the (text, inline keyboard) for this viewer's segment.

    The persistent menu is a SEPARATE markup (`menu_keyboard`) because Telegram allows only one markup per
    message; `funnel.start_plain` sends it alongside.
    """
    kb = InlineKeyboardBuilder()

    # Primary CTA first: it is what the product IS (#13), and what a reel viewer came for (#1).
    cinema = _cinema_button(t("btn.open_cinema"))
    if cinema is not None:
        kb.row(cinema)

    live = _cinema_button(t("btn.open_zortv"), path="/live")
    if live is not None:
        kb.row(live)

    greeting = t("start.hello_named", name=name) if name else t("start.hello")
    body = (
        t("start.cold", channel=settings.entitlement_channel_url or "@tezkinotop") if is_new else t("start.returning")
    )

    parts = [greeting, body]
    proof = _headline_line(await stats.headline())
    if proof:
        parts.append(proof)
    text = "\n\n".join(p for p in parts if p)

    # File Manager is a real feature but no longer the headline — secondary row.
    kb.row(await web_entry_button(telegram_id, t("btn.my_library")))

    if is_bot_admin(telegram_id):
        kb.row(InlineKeyboardButton(text=t("btn.admin_console"), callback_data="getme:nav:home"))
        text = f"{text}\n\n{t('start.admin_note')}"

    return text, kb.as_markup()
