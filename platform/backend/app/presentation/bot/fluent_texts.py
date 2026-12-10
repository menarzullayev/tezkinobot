"""Bot UI texts rendered with Fluent (`locales/<lang>/messages.ftl`), next to the .po catalogue until the outputs match.

Keys use dashes in Fluent ids (``auth.restricted`` is ``auth-restricted``). Arguments are formatted as text with no
isolation marks, so the output equals the old str.format rendering. A part longer than fluent.runtime's 2500-character
default is allowed (1_000_000): a long argument must not turn into ``{???}``. A format error is logged with the key
and the language only, never with the argument values.
"""

import logging
from functools import lru_cache
from pathlib import Path

from fluent.runtime import FluentBundle, FluentResource
from fluent.runtime import resolver as _fluent_resolver

log = logging.getLogger("tezkino.i18n")

_fluent_resolver.MAX_PART_LENGTH = 1_000_000

LOCALES_DIR = Path(__file__).resolve().parent / "locales"


@lru_cache(maxsize=8)
def _bundle(lang: str) -> FluentBundle:
    bundle = FluentBundle([lang], use_isolating=False)
    bundle.add_resource(FluentResource((LOCALES_DIR / lang / "messages.ftl").read_text(encoding="utf-8")))
    return bundle


def render(lang: str, key: str, **params: object) -> str:
    bundle = _bundle(lang)
    message = bundle.get_message(key.replace(".", "-"))
    if message is None or message.value is None:
        raise KeyError(f"unknown bot text key: {key!r} (lang={lang!r})")
    text, errors = bundle.format_pattern(message.value, params)
    if errors:
        log.warning("fluent format error key=%s lang=%s", key, lang)
    return str(text)


def render_plural(lang: str, key: str, n: int, **params: object) -> str:
    return render(lang, key, n=n, **params)
