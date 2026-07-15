"""Central Markdown→HTML markup for the aiogram command bot, with a two-part safety boundary.

The migrated funnel + File Manager handlers author their message text in a tiny legacy-Markdown dialect:
``**bold**``, ``__italic__`` and ``\\`code\\```. That dialect is unsafe under Telegram's *legacy*
``Markdown`` parse mode — command names such as ``/logout_all`` / ``/newfolder`` contain a literal ``_``,
which legacy Markdown reads as an unclosed italic and rejects with ``can't parse entities`` (this broke
``/help`` live). The bot therefore runs in **HTML** parse mode (see ``build_bot``).

Safety is a **two-part boundary** — you need BOTH:

1. :func:`md_escape` at every **interpolation site** (before a user-controlled value — file/folder name, a
   raw command arg, a JWT-bearing URL — is placed into an author template). It neutralises the markup
   metacharacters ``` ` ``` ``*`` ``_`` (and ``&`` ``<`` ``>``) that a *user value* might contain, so they
   render as literal characters and can never pair with the author's markers (or with each other) to emit
   overlapping / unbalanced tags. Escaping only at the send boundary is *not enough*: once a user value is
   concatenated into the template, an author ``**`` and a user ``*`` are indistinguishable, so the fix must
   happen while the two are still separable — at interpolation.

2. :func:`md_to_html` at the single **send boundary** (``_HtmlMarkupBot.__call__``). It escapes the author
   template's own ``&`` ``<`` ``>`` and converts the author's paired ``**`` / ``__`` / ``` ` ``` markers to
   ``<b>`` / ``<i>`` / ``<code>``.

Both are pure functions so they unit-test in isolation (``test_tgbot_markup.py``).

Why HTML entities (not stripping) for :func:`md_escape`: a stray user ``` ` ``` or ``_`` could cross-pair
with the *author's* markers elsewhere in the same message, so it is not enough to break pairs *within* the
user value — the metacharacter must not survive as a literal marker character at all. Encoding it as an HTML
entity (``` ` ``` → ``&#96;``, ``*`` → ``&#42;``, ``_`` → ``&#95;``) makes it inert to the pair regexes while
still rendering as the original glyph, and is lossless (the value in the DB is untouched — we escape at
*display* time only). For this to survive :func:`md_to_html`, that function escapes ``&`` **only when it is
not already the start of an entity**, so the entities :func:`md_escape` emitted pass through unchanged.
"""

import re

# Escape a bare ``&`` (one that does NOT already start an HTML entity like ``&amp;`` / ``&#96;``). This lets
# author-authored ``&`` become ``&amp;`` while leaving intact the entities that md_escape already produced
# for interpolated user content.
_BARE_AMP = re.compile(r"&(?![#A-Za-z0-9]+;)")

# Paired-marker patterns. All are non-greedy and require a non-empty body, so a lone ``*`` / ``_`` / `` ` ``
# can never open a run. ``[\s\S]`` (not ``.``) lets a bold/italic/code run span newlines, which some
# multi-line help blocks rely on.
_BOLD = re.compile(r"\*\*([\s\S]+?)\*\*")
_ITALIC = re.compile(r"__([\s\S]+?)__")
_CODE = re.compile(r"`([^`]+?)`")


def md_escape(value: str) -> str:
    """Neutralise a user-controlled value so it renders literally through :func:`md_to_html`.

    Apply this to every value that a user can influence (file / folder names, raw ``/newfolder`` args,
    JWT-bearing URLs) *at the point it is interpolated into an author template*. HTML-escapes ``& < >`` and
    then HTML-entity-encodes the three markup markers ``` ` ``` ``*`` ``_`` so they cannot form or close a
    pair. The result is safe to embed inside author markup — e.g. ``f"renamed to **{md_escape(name)}**"``.
    """
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return value.replace("`", "&#96;").replace("*", "&#42;").replace("_", "&#95;")


def md_to_html(text: str) -> str:
    """Convert the bot's limited legacy-Markdown dialect to Telegram-safe HTML (send boundary).

    Order is load-bearing: escape the template's own HTML special characters first — ``&`` only when it is
    *not* already an entity (so :func:`md_escape` output survives), then ``<`` / ``>`` (interpolated user
    ``<`` / ``>`` were already turned into entities by :func:`md_escape`, so only author brackets remain) —
    then translate the paired markers. A lone ``_`` in an author string such as ``/logout_all`` stays a lone
    ``_`` because the ``__...__`` regex only matches pairs.

    Idempotency is *not* guaranteed and it is applied exactly once, at the send boundary.
    """
    # 1. HTML-escape the author template. ``&`` first (entity-aware), then ``<`` / ``>``.
    text = _BARE_AMP.sub("&amp;", text)
    text = text.replace("<", "&lt;").replace(">", "&gt;")

    # 2. Convert the author's paired markers. ``code`` last so its literal body is preserved verbatim.
    text = _BOLD.sub(r"<b>\1</b>", text)
    text = _ITALIC.sub(r"<i>\1</i>", text)
    text = _CODE.sub(r"<code>\1</code>", text)
    return text
