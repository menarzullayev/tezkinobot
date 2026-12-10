"""Bot UI texts rendered with Fluent (`locales/<lang>/messages.ftl`).

Keys use dashes in Fluent ids (``auth.restricted`` is ``auth-restricted``). Arguments are formatted as text with no
isolation marks, so the output equals the old str.format rendering. A part longer than fluent.runtime's 2500-character
default is allowed (1_000_000): a long argument must not turn into ``{???}``. A format error is logged with the key
and the language only, never with the argument values.

:func:`register` adds copy that is not in ``messages.ftl`` yet (a section's own strings, Python ``str.format`` style);
it is consulted before the Fluent bundle and lasts for the process.
"""

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

from fluent.runtime import FluentBundle, FluentResource
from fluent.runtime import resolver as _fluent_resolver
from fluent.syntax import FluentParser, visitor
from fluent.syntax import ast as fluent_ast

log = logging.getLogger("tezkino.i18n")

_fluent_resolver.MAX_PART_LENGTH = 1_000_000

LOCALES_DIR = Path(__file__).resolve().parent / "locales"
_FILE = "messages.ftl"
_overlay: dict[str, dict[str, str]] = {}


def _source(lang: str) -> str:
    return (LOCALES_DIR / lang / _FILE).read_text(encoding="utf-8")


@lru_cache(maxsize=8)
def _bundle(lang: str) -> FluentBundle:
    bundle = FluentBundle([lang], use_isolating=False)
    bundle.add_resource(FluentResource(_source(lang)))
    return bundle


def _fluent_id(key: str) -> str:
    return key.replace(".", "-")


class _Variables(visitor.Visitor):
    def __init__(self) -> None:
        self.names: set[str] = set()

    def visit_VariableReference(self, node: fluent_ast.VariableReference) -> None:
        self.names.add(node.id.name)
        self.generic_visit(node)


@lru_cache(maxsize=8)
def _variables(lang: str) -> dict[str, tuple[str, ...]]:
    """Fluent id -> the variables its message uses (sorted), read once per language."""
    found: dict[str, tuple[str, ...]] = {}
    for entry in FluentParser().parse(_source(lang)).body:
        if isinstance(entry, fluent_ast.Message) and entry.value is not None:
            names = _Variables()
            names.visit(entry.value)
            found[entry.id.name] = tuple(sorted(names.names))
    return found


def locales() -> frozenset[str]:
    """Every language folder that holds a `messages.ftl`."""
    if not LOCALES_DIR.is_dir():
        return frozenset()
    return frozenset(child.name for child in LOCALES_DIR.iterdir() if (child / _FILE).is_file())


def message_ids(lang: str) -> frozenset[str]:
    """Dotted keys of a language's `messages.ftl`. A syntax error raises ``ValueError`` (the coverage gate relies on it)."""
    ids: set[str] = set()
    for entry in FluentParser().parse(_source(lang)).body:
        if isinstance(entry, fluent_ast.Junk):
            raise ValueError(f"{lang}: malformed Fluent entry")
        if isinstance(entry, fluent_ast.Message) and entry.value is not None:
            ids.add(entry.id.name.replace("-", "."))
    return frozenset(ids)


def register(lang: str, key: str, template: str) -> None:
    """Add a copy string (``str.format`` placeholders) for ``key`` in ``lang``; it wins over `messages.ftl`."""
    _overlay.setdefault(lang, {})[key] = template


def reload() -> None:
    """Drop the parsed bundles so the next lookup re-reads `messages.ftl` (tests point LOCALES_DIR elsewhere)."""
    _bundle.cache_clear()
    _variables.cache_clear()


def has_message(lang: str, key: str) -> bool:
    if key in _overlay.get(lang, {}):
        return True
    bundle = _bundle(lang)
    fluent_id = _fluent_id(key)
    return bundle.has_message(fluent_id) and bundle.get_message(fluent_id).value is not None


def render(lang: str, key: str, **params: Any) -> str:
    template = _overlay.get(lang, {}).get(key)
    if template is not None:
        return template.format(**params) if params else template
    if not has_message(lang, key):
        raise KeyError(f"unknown bot text key: {key!r} (lang={lang!r})")
    bundle = _bundle(lang)
    pattern = bundle.get_message(_fluent_id(key)).value
    if pattern is None:  # has_message() already rejects this; kept for the type checker
        raise KeyError(f"unknown bot text key: {key!r} (lang={lang!r})")
    if not params:  # no arguments: the template as it is, its {placeholders} left in place (the old contract)
        params = {name: "{" + name + "}" for name in _variables(lang).get(_fluent_id(key), ())}
    text, errors = bundle.format_pattern(pattern, params)
    if errors:
        log.warning("fluent format error key=%s lang=%s", key, lang)
    return str(text)


def render_plural(lang: str, key: str, n: int, **params: Any) -> str:
    return render(lang, key, n=n, **params)
