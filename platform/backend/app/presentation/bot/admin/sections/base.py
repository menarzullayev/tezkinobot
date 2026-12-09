"""The section-registry CONTRACT — the linchpin that lets the admin console grow one file at a time.

A :class:`Section` is a self-contained sub-panel of the ``/getme`` console (Diagnostics, Metrics, …). Each lives
in its own ``admin/sections/<id>.py`` module, SELF-REGISTERS at import via :func:`register`, and (if it owns
callbacks) appends its aiogram ``Router`` to :data:`SECTION_ROUTERS`. Adding a section is therefore a NEW FILE plus
one line in :mod:`app.presentation.bot.admin.sections` ``__init__`` (the package importer) — never an edit to a central list,
so two section-builder agents never touch the same line and never merge-conflict.

The shell (:mod:`app.presentation.bot.admin.panel`) drives everything through this contract:

* it runs the ONE shared :func:`_gather` (get_me / commands / menu / webhook / stars / db) once per interaction and
  hands the result to every section as :class:`PanelContext` ``signals`` — sections never re-fetch a shared probe;
* it builds the dashboard's navigation keyboard from :data:`SECTIONS` (icon + localized ``title_key``, ordered by
  ``order``);
* on ``getme:nav:<id>`` it calls the section's ``render`` (+ optional ``keyboard``) and edits the panel in place.

See ``_contract.md`` (next to this file) for the full, example-driven spec a section builder reads.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # import-cycle-free typing: the shell imports this module, so keep runtime deps out
    from aiogram import Bot, Router
    from aiogram.types import InlineKeyboardMarkup

    from app.presentation.bot.admin.panel import PanelData


@dataclass(frozen=True, slots=True)
class PanelContext:
    """Everything a section needs to render, threaded by the shell — sections stay pure (no live fetch of shared data).

    ``bot`` is the live aiogram ``Bot`` (a section MAY call it for section-specific data, but the SHARED probes are
    already in ``signals`` — do not re-fetch those). ``admin_id`` is the acting admin's telegram id (also their DM
    chat id — the scope for a menu-button read/write). ``locale`` is the acting admin's UI language (already the
    active i18n contextvar, so ``t("key")`` renders correctly without passing it; exposed here for explicit use).
    ``signals`` is the shared :class:`~app.presentation.bot.panel.PanelData` from the ONE :func:`_gather` the shell ran — keys:
    ``me`` · ``commands`` · ``menu`` · ``webhook`` · ``stars`` · ``db_ok`` (see ``_contract.md``).
    """

    bot: Bot
    admin_id: int
    locale: str
    signals: PanelData


# ``render`` returns the sub-panel BODY as markup-dialect text (``**bold**`` / `` `code` `` / ``>>> `` blockquote /
# emoji glyphs) — the send boundary (``_HtmlMarkupBot``) brands the emoji and converts the markup, so a section
# NEVER hand-writes HTML tags. ``keyboard`` returns the section's action buttons (or ``None`` for a read-only
# section); the shell appends the ⬅️ back button, so a section MUST NOT add its own back row.
RenderFn = Callable[[PanelContext], Awaitable[str]]
KeyboardFn = Callable[[PanelContext], "Awaitable[InlineKeyboardMarkup | None]"]


async def _no_keyboard(_ctx: PanelContext) -> InlineKeyboardMarkup | None:
    """Default ``keyboard`` for a read-only section — the shell still adds the ⬅️ back button."""
    return None


@dataclass(frozen=True, slots=True)
class Section:
    """One navigable sub-panel of the console.

    ``id`` is the stable callback token (``getme:nav:<id>`` navigates to it, ``getme:sec:<id>:<action>`` is its
    action namespace) — ``[a-z_]``, unique across sections. ``icon`` is a premium-emoji glyph shown on the nav
    button (branded at the send boundary). ``title_key`` is the i18n key of the section's localized title
    (``getme.sec.<id>.title`` by convention). ``order`` sorts the nav grid (ascending). ``render`` builds the
    sub-panel body; ``keyboard`` (optional, defaults to none) builds its action buttons — the shell adds ⬅️ back.
    """

    id: str
    icon: str
    title_key: str
    order: int
    render: RenderFn
    keyboard: KeyboardFn = _no_keyboard


# The registry: id → Section. Populated by :func:`register` when each section module is imported (the
# ``admin.sections`` package ``__init__`` imports every submodule, triggering their module-level ``register(...)``).
SECTIONS: dict[str, Section] = {}

# Every section that owns callbacks appends its ``Router`` here at import; the dispatcher wiring
# (:func:`app.presentation.bot.admin.build_admin_routers`) includes each one BEFORE the terminal fallback router.
SECTION_ROUTERS: list[Router] = []


def register(section: Section) -> Section:
    """Register ``section`` in :data:`SECTIONS` (id-keyed). Returns it so a module can ``SECTION = register(...)``.

    A duplicate id is a programming error (two sections claiming the same nav slot / callback namespace), so it
    raises loudly at import rather than silently overwriting — the console fails fast in dev, never ships a
    shadowed section.
    """
    if section.id in SECTIONS:
        raise ValueError(f"duplicate admin section id: {section.id!r} (already registered)")
    SECTIONS[section.id] = section
    return section


def ordered_sections() -> list[Section]:
    """Every registered section, sorted by ``order`` then ``id`` — the stable nav-grid + Phase-2 slot-in order."""
    return sorted(SECTIONS.values(), key=lambda s: (s.order, s.id))
