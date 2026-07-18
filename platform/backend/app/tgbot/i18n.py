"""Bot UI string catalog — gettext/`.po`, symbolic dotted-key, per-user locale (ADR-019).

The bot's user-facing copy lives in `locales/<code>/LC_MESSAGES/bot.po`, one file per language. The **msgid is a
symbolic dotted key** (`login.code_used`), the **msgstr is the translation** — so the ~247 handler call sites keep
writing ``t("login.code_used")`` unchanged while the copy scales to 100+ languages (drop in a `.po`, restart).

`uz` is the **reference** (msgstr = the authored Uzbek, 100% filled). `ru`/`en`/`kk` are skeletons that fall back
shown per-key until translated: a missing translation in a selected locale renders the SLUG (the key) as a
visible placeholder — NOT the uz text (PO 2026-07-19). A genuinely-unknown key raises KeyError (dev fail-loud).

The handlers keep the tiny legacy-Markdown dialect (``**bold**`` / ``\\`code\\``` / ``__italic__``): the templates
still carry those markers and :func:`app.tgbot.markup.md_to_html` converts them at the send boundary. Interpolated
*user* values are wrapped in :func:`app.tgbot.markup.md_escape` **at the call site** — never escape the template.

Locale resolution is a :data:`current_locale` **contextvar** the aiogram locale middleware sets per update
(:func:`app.tgbot.middleware.LocaleMiddleware`); :func:`t` reads it, so no call site passes a locale. Default is
always ``uz`` (first contact / anonymous) — auto ``language_code`` detection is deliberately NOT used (ADR-019).

`.po → .mo` is compiled with Babel at import (only when the `.mo` is missing or older than the `.po`), so dropping
a new/edited `.po` and restarting just works. Prod may pre-compile the `.mo`; the auto-compile is a dev convenience.
"""

from __future__ import annotations

import contextvars
import gettext as _gettext
import logging
import threading
from pathlib import Path
from typing import Any

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po

logger = logging.getLogger("tezkino.tgbot.i18n")

DEFAULT_LOCALE = "uz"
_DOMAIN = "bot"
_LOCALES_DIR = Path(__file__).resolve().parent / "locales"
_PO_NAME = f"{_DOMAIN}.po"
_MO_NAME = f"{_DOMAIN}.mo"

# Set per-update by the locale middleware; read by :func:`t`. Default uz covers anonymous / pre-middleware calls
# (e.g. a unit test calling ``t`` directly) so a resolution gap never crashes — it just renders Uzbek.
current_locale: contextvars.ContextVar[str] = contextvars.ContextVar("current_locale", default=DEFAULT_LOCALE)

_lock = threading.Lock()
_TRANSLATIONS: dict[str, _gettext.NullTranslations] = {}
# Auto-discovered from the locales dir (any subdir with LC_MESSAGES/bot.po). Always includes the reference.
SUPPORTED_LOCALES: frozenset[str] = frozenset({DEFAULT_LOCALE})
# Every msgid the reference (uz) defines — the "known keys" set. `t()` distinguishes a genuinely-unknown key
# (gettext echoes the msgid AND it is not here → KeyError) from a merely-untranslated known one (→ slug placeholder).
_REFERENCE_KEYS: frozenset[str] = frozenset()
# Every reference template string (singular + each plural form) — exposed for the markup-balance test.
_REFERENCE_TEMPLATES: tuple[str, ...] = ()


# ─────────────────────────────── discovery + compile ───────────────────────────────


def _locale_dir(locale: str) -> Path:
    return _LOCALES_DIR / locale / "LC_MESSAGES"


def _discover_locales() -> set[str]:
    """Every locale with a `LC_MESSAGES/bot.po` under the locales dir — 100+ languages scale by dropping a file."""
    found: set[str] = set()
    if not _LOCALES_DIR.is_dir():
        return found
    for child in _LOCALES_DIR.iterdir():
        if child.is_dir() and (child / "LC_MESSAGES" / _PO_NAME).is_file():
            found.add(child.name)
    return found


def _read_catalog(po_path: Path, *, abort_invalid: bool = False) -> Any:
    with po_path.open("rb") as fh:
        return read_po(fh, abort_invalid=abort_invalid)


def _compile_po(po_path: Path, mo_path: Path) -> None:
    """Compile `bot.po` → `bot.mo`, DROPPING untranslated (empty) messages first.

    gettext falls through to the fallback chain only for a msgid that is *absent* from the `.mo`. Babel's
    ``write_mo`` already omits empty *singular* msgstrs, but it keeps empty *plural* forms — an empty plural form
    would return an empty string instead of the msgid slug. Deleting every empty-translation message up front makes
    a missing translation uniformly echo the msgid (slug) for both singular and plural. Written atomically (temp + replace)
    so a concurrent import never observes a half-written `.mo`.
    """
    catalog = _read_catalog(po_path)
    for message in list(catalog):
        if not message.id:  # keep the header (empty msgid carries the metadata)
            continue
        string = message.string
        translated = any(string) if isinstance(string, (list, tuple)) else bool(string)
        if not translated:
            catalog.delete(message.id, context=message.context)
    tmp = mo_path.parent / (mo_path.name + ".tmp")
    with tmp.open("wb") as fh:
        write_mo(fh, catalog)
    tmp.replace(mo_path)


def _ensure_compiled(locale: str) -> Path | None:
    """Ensure `bot.mo` exists and is newer than `bot.po`; (re)compile if stale. Return the `.mo` path or None."""
    lc = _locale_dir(locale)
    po = lc / _PO_NAME
    mo = lc / _MO_NAME
    if not po.is_file():
        return None
    if not mo.is_file() or mo.stat().st_mtime < po.stat().st_mtime:
        try:
            _compile_po(po, mo)
        except Exception:  # noqa: BLE001 — a bad/locked .po must not crash the bot; fall back to any prior .mo
            logger.warning("i18n: failed to compile %s", po, exc_info=True)
            return mo if mo.is_file() else None
    return mo


def _load_translation(locale: str) -> _gettext.NullTranslations:
    mo = _ensure_compiled(locale)
    if mo is None or not mo.is_file():
        return _gettext.NullTranslations()
    with mo.open("rb") as fh:
        return _gettext.GNUTranslations(fh)


def _reference_data() -> tuple[frozenset[str], tuple[str, ...]]:
    """Read the uz reference `.po` → (set of every msgid, tuple of every filled template string)."""
    po = _locale_dir(DEFAULT_LOCALE) / _PO_NAME
    if not po.is_file():
        return frozenset(), ()
    keys: set[str] = set()
    templates: list[str] = []
    for message in _read_catalog(po):
        if not message.id:
            continue
        if isinstance(message.id, (list, tuple)):  # plural: id is (singular, plural); singular is the lookup key
            keys.add(message.id[0])
            templates.extend(form for form in message.string if form)
        else:
            keys.add(message.id)
            if message.string:
                templates.append(message.string)
    return frozenset(keys), tuple(templates)


def reload() -> None:
    """(Re)discover locales, compile stale `.mo`s, and rebuild the translation table.

    Called once at import. Call again after dropping a new `.po` at runtime (tests do). NO uz fallback is chained:
    an empty/missing msgstr resolves to the SLUG (key) placeholder, so untranslated strings are visible.
    """
    global SUPPORTED_LOCALES, _TRANSLATIONS, _REFERENCE_KEYS, _REFERENCE_TEMPLATES
    with _lock:
        discovered = _discover_locales()
        discovered.add(DEFAULT_LOCALE)  # the reference is mandatory even if its dir vanished
        base = _load_translation(DEFAULT_LOCALE)
        translations: dict[str, _gettext.NullTranslations] = {DEFAULT_LOCALE: base}
        for locale in discovered:
            if locale == DEFAULT_LOCALE:
                continue
            # NO uz fallback (PO 2026-07-19): when a selected language is missing a translation, show the SLUG
            # (the key itself) as a visible placeholder — NOT the uz text. This surfaces untranslated strings
            # instead of silently masking them with Uzbek. gettext echoes the msgid for a missing key → t() returns
            # that key (a known key → slug placeholder; an unknown key → KeyError). uz is the complete reference,
            # so it never shows a slug.
            translation = _load_translation(locale)
            translations[locale] = translation
        keys, templates = _reference_data()
        SUPPORTED_LOCALES = frozenset(discovered)
        _TRANSLATIONS = translations
        _REFERENCE_KEYS = keys
        _REFERENCE_TEMPLATES = templates


# ─────────────────────────────── locale contextvar ───────────────────────────────


def set_locale(locale: str) -> contextvars.Token[str]:
    """Set the active locale for the current context (used by the middleware). Unknown → DEFAULT_LOCALE."""
    resolved = locale if locale in SUPPORTED_LOCALES else DEFAULT_LOCALE
    return current_locale.set(resolved)


def reset_locale(token: contextvars.Token[str]) -> None:
    current_locale.reset(token)


def ordered_locales() -> list[str]:
    """Supported locales with the default first, the rest alphabetical — a stable order for the /language menu."""
    return [DEFAULT_LOCALE, *sorted(SUPPORTED_LOCALES - {DEFAULT_LOCALE})]


# ─────────────────────────────── lookup ───────────────────────────────


def _translation_for(locale: str | None) -> tuple[str, _gettext.NullTranslations]:
    loc = locale if locale is not None else current_locale.get()
    if loc not in _TRANSLATIONS:
        loc = DEFAULT_LOCALE
    return loc, _TRANSLATIONS.get(loc) or _TRANSLATIONS[DEFAULT_LOCALE]


def t(key: str, /, *, locale: str | None = None, **params: object) -> str:
    """Look up a UI string by dotted ``key`` in the active locale and interpolate ``params`` via ``str.format``.

    The locale comes from the :data:`current_locale` contextvar (set per update by the middleware) unless an
    explicit ``locale=`` is passed. A missing translation in the selected locale renders the SLUG (key) as a
    placeholder — never the uz text; a genuinely-unknown key (present in NO catalog) raises :class:`KeyError`.
    Interpolate *user* values with :func:`app.tgbot.markup.md_escape` at the call site — the template is trusted.
    """
    loc, translation = _translation_for(locale)
    text = translation.gettext(key)
    if text == key and key not in _REFERENCE_KEYS:  # gettext echoes the msgid when found nowhere
        raise KeyError(f"unknown bot i18n key: {key!r} (locale={loc!r})")
    return text.format(**params) if params else text


def ngettext(singular: str, plural: str, n: int, /, *, locale: str | None = None, **params: object) -> str:
    """Plural-aware lookup (gettext plural machinery, per-locale ``Plural-Forms``). ``n`` is always available as
    ``{n}`` in the template. A missing plural translation renders the msgid (slug) placeholder; unknown key raises."""
    loc, translation = _translation_for(locale)
    if singular not in _REFERENCE_KEYS:
        raise KeyError(f"unknown bot i18n plural key: {singular!r} (locale={loc!r})")
    text = translation.ngettext(singular, plural, n)
    return text.format(n=n, **params)


# ─────────────────────────────── tooling / test surface ───────────────────────────────


def reference_keys() -> frozenset[str]:
    """Every msgid the uz reference defines (the drift/coverage baseline)."""
    return _REFERENCE_KEYS


def reference_templates() -> tuple[str, ...]:
    """Every reference template string (for the markup-balance test)."""
    return _REFERENCE_TEMPLATES


def po_message_ids(locale: str, *, abort_invalid: bool = True) -> set[Any]:
    """Raw msgid set of a locale's `.po` (excludes the header). Plural ids are ``(singular, plural)`` tuples.

    Used by the coverage/drift check. ``abort_invalid=True`` makes a malformed `.po` raise instead of parsing
    silently — a lint gate wants that to fail.
    """
    po = _locale_dir(locale) / _PO_NAME
    catalog = _read_catalog(po, abort_invalid=abort_invalid)
    return {message.id for message in catalog if message.id}


reload()
