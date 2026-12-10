"""Bot UI string catalog — Fluent (`locales/<code>/messages.ftl`), symbolic dotted-key, per-user locale (ADR-019).

The bot's user-facing copy lives in `locales/<code>/messages.ftl`, one file per language (rendered by
:mod:`app.presentation.bot.fluent_texts`). The **key is a symbolic dotted key** (`login.code_used`), so call sites
write ``t("login.code_used")`` and the copy scales to more languages by dropping in a `messages.ftl`.

`uz` is the **reference**. A missing translation in a selected locale renders the SLUG (the key) as a visible
placeholder — NOT the uz text (PO 2026-07-19). A genuinely-unknown key raises KeyError (dev fail-loud).

The handlers keep the tiny legacy-Markdown dialect (``**bold**`` / ``\\`code\\``` / ``__italic__``): the templates
still carry those markers and :func:`app.presentation.bot.markup.md_to_html` converts them at the send boundary.
Interpolated *user* values are wrapped in :func:`app.presentation.bot.markup.md_escape` **at the call site** — never
escape the template.

Locale resolution is a :data:`current_locale` **contextvar** the aiogram locale middleware sets per update
(:func:`app.presentation.bot.middleware.LocaleMiddleware`); :func:`t` reads it, so no call site passes a locale. Default
is always ``uz`` (first contact / anonymous) — auto ``language_code`` detection is deliberately NOT used (ADR-019).
"""

from __future__ import annotations

import contextvars

from app.presentation.bot import fluent_texts

DEFAULT_LOCALE = "uz"

# Set per-update by the locale middleware; read by :func:`t`. Default uz covers anonymous / pre-middleware calls
# (e.g. a unit test calling ``t`` directly) so a resolution gap never crashes — it just renders Uzbek.
current_locale: contextvars.ContextVar[str] = contextvars.ContextVar("current_locale", default=DEFAULT_LOCALE)

# Discovered from the locales dir (any language folder with a messages.ftl). Always includes the reference.
SUPPORTED_LOCALES: frozenset[str] = frozenset({DEFAULT_LOCALE})
# Every key the reference (uz) defines, plus keys a section registers with :func:`register_reference_keys`. `t()`
# tells a genuinely-unknown key (in neither set → KeyError) from a known one that is untranslated in the chosen
# language (→ slug placeholder).
_UZ_KEYS: frozenset[str] = frozenset()
_REGISTERED_KEYS: frozenset[str] = frozenset()


def reload() -> None:
    """Re-discover the locales and re-read the reference keys. Called once at import; tests call it again."""
    global SUPPORTED_LOCALES, _UZ_KEYS
    fluent_texts.reload()
    SUPPORTED_LOCALES = frozenset(fluent_texts.locales() | {DEFAULT_LOCALE})
    _UZ_KEYS = fluent_texts.message_ids(DEFAULT_LOCALE)


def register_reference_keys(keys: frozenset[str]) -> None:
    """Make keys known to :func:`t` before their copy is in a catalogue: an untranslated key renders its slug."""
    global _REGISTERED_KEYS
    _REGISTERED_KEYS = _REGISTERED_KEYS | keys


def set_locale(locale: str) -> contextvars.Token[str]:
    """Set the active locale for the current context (used by the middleware). Unknown → DEFAULT_LOCALE."""
    resolved = locale if locale in SUPPORTED_LOCALES else DEFAULT_LOCALE
    return current_locale.set(resolved)


def reset_locale(token: contextvars.Token[str]) -> None:
    current_locale.reset(token)


def ordered_locales() -> list[str]:
    """Supported locales with the default first, the rest alphabetical — a stable order for the /language menu."""
    return [DEFAULT_LOCALE, *sorted(SUPPORTED_LOCALES - {DEFAULT_LOCALE})]


def _known(key: str) -> bool:
    return key in _UZ_KEYS or key in _REGISTERED_KEYS


def _locale(locale: str | None) -> str:
    loc = locale if locale is not None else current_locale.get()
    return loc if loc in SUPPORTED_LOCALES else DEFAULT_LOCALE


def t(key: str, /, *, locale: str | None = None, **params: object) -> str:
    """Look up a UI string by dotted ``key`` in the active locale and interpolate ``params``.

    A missing translation in the selected locale renders the SLUG (key) as a placeholder — never the uz text; a
    genuinely-unknown key raises :class:`KeyError`. Interpolate *user* values with
    :func:`app.presentation.bot.markup.md_escape` at the call site — the template is trusted.
    """
    if not _known(key):
        raise KeyError(f"unknown bot i18n key: {key!r}")
    loc = _locale(locale)
    if not fluent_texts.has_message(loc, key):
        return key
    return fluent_texts.render(loc, key, **params)


def ngettext(singular: str, plural: str, n: int, /, *, locale: str | None = None, **params: object) -> str:
    """Plural-aware lookup: the language's plural form for ``n`` (``{$n}`` in the template). A missing translation
    renders the slug — the singular msgid for ``n == 1``, the plural msgid otherwise; an unknown key raises."""
    if not _known(singular):
        raise KeyError(f"unknown bot i18n plural key: {singular!r}")
    loc = _locale(locale)
    if not fluent_texts.has_message(loc, singular):
        return singular if n == 1 else plural
    return fluent_texts.render_plural(loc, singular, n, **params)


def reference_keys() -> frozenset[str]:
    """Every key the reference defines (the drift/coverage baseline)."""
    return _UZ_KEYS


reload()
