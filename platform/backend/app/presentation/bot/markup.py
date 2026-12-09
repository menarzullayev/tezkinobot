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
   template's own ``&`` ``<`` ``>``, converts the author's paired ``**`` / ``__`` / ``` ` ``` markers to
   ``<b>`` / ``<i>`` / ``<code>``, and wraps any run of ``>>> ``-prefixed lines in a single balanced
   ``<blockquote expandable>`` … ``</blockquote>`` (the collapsed technical view the admin ``/getme`` panel uses).

Both are pure functions so they unit-test in isolation (``test_tgbot_markup.py``).

Why HTML entities (not stripping) for :func:`md_escape`: a stray user ``` ` ``` or ``_`` could cross-pair
with the *author's* markers elsewhere in the same message, so it is not enough to break pairs *within* the
user value — the metacharacter must not survive as a literal marker character at all. Encoding it as an HTML
entity (``` ` ``` → ``&#96;``, ``*`` → ``&#42;``, ``_`` → ``&#95;``) makes it inert to the pair regexes while
still rendering as the original glyph, and is lossless (the value in the DB is untouched — we escape at
*display* time only). For this to survive :func:`md_to_html`, that function escapes ``&`` **only when it is
not already the start of an entity**, so the entities :func:`md_escape` emitted pass through unchanged.
"""

import functools
import re

from .emoji_base import base_glyphs, resolve_emoji_id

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

# Expandable-blockquote marker (Telegram ``<blockquote expandable>``). The bot's HTML parse mode supports the
# tag, but ``md_to_html`` HTML-escapes ``<`` / ``>`` in the author template first, so a literal ``<blockquote>``
# would become ``&lt;blockquote&gt;`` and render as text. This sentinel lets an author mark blockquote lines in
# the same Markdown-ish dialect without hand-writing tags: every author LINE that starts with ``>>> `` (the marker
# + one space) is a blockquote line, and a contiguous run of them becomes ONE balanced ``<blockquote expandable>``
# … ``</blockquote>``. The wrapping happens AFTER the ``<`` / ``>`` escape (which turns the author ``>>> `` into
# ``&gt;&gt;&gt; ``), so we match the ESCAPED marker and the emitted ``<blockquote>`` tags are the only raw ``<>``
# left in the string — the balance invariant is preserved (one open, one close per run). NOTE: a user value whose
# escaped form is ``&gt;&gt;&gt; `` at a line start WOULD open a (still-balanced) blockquote — but every caller
# interpolates user content AFTER a line prefix (``📄 `id` | {name}``) and ``sanitize_filename`` strips newlines,
# so no user value reaches column 0; only author templates author ``>>> `` lines (and those bodies are literal
# constants). The blockquote is thus author-only in practice; ``>>>`` (not a lone ``>``) also avoids collision with
# the ``&gt;``-escaped ``>`` that appears mid-line in ordinary copy.
_BLOCKQUOTE_MARKER = ">>> "
_BLOCKQUOTE_MARKER_ESCAPED = "&gt;&gt;&gt; "  # what ``>>> `` becomes after the ``<`` / ``>`` escape
# Match a run of consecutive blockquote-marked lines in the ALREADY-ESCAPED text (leading marker is entity-escaped).
_BLOCKQUOTE_RUN = re.compile(r"(?:^&gt;&gt;&gt; .*(?:\n|$))+", re.MULTILINE)

# Custom-emoji (Telegram premium ``<tg-emoji emoji-id="…">glyph</tg-emoji>``) marker. Same problem as the
# blockquote: a literal ``<tg-emoji>`` in an author string would be HTML-escaped to text. The admin /getme panel
# emits BRANDED ✅/❌ via :func:`custom_emoji`, which writes a sentinel ``⟦emoji:<id>:<glyph>⟧`` (private-use
# brackets that cannot appear in normal copy). ``md_to_html`` turns it into the real tag AFTER the ``<`` / ``>``
# escape, so the emitted tag is trusted and balanced (one open + one close per marker). The ``<id>`` is a bare
# integer (validated by :func:`custom_emoji`), so no user value ever reaches the tag attribute.
_CE_OPEN, _CE_CLOSE = "⟦emoji:", "⟧"  # ⟦ … ⟧ (mathematical white square brackets; md_escape'd out of user copy)
# ASCII-strict digits only (``re.ASCII`` — a bare Telegram document id is ASCII), so a stray non-ASCII digit can
# never reach the tag attribute. A user value can't form this sentinel anyway (md_escape encodes ⟦/⟧), so this is
# defence-in-depth on the author-side ``custom_emoji`` emitter.
_CUSTOM_EMOJI = re.compile(r"⟦emoji:(\d+):(.+?)⟧", re.ASCII)


def md_escape(value: str) -> str:
    """Neutralise a user-controlled value so it renders literally through :func:`md_to_html`.

    Apply this to every value that a user can influence (file / folder names, raw ``/newfolder`` args,
    JWT-bearing URLs) *at the point it is interpolated into an author template*. HTML-escapes ``& < >`` and
    then HTML-entity-encodes the three markup markers ``` ` ``` ``*`` ``_`` so they cannot form or close a
    pair. The result is safe to embed inside author markup — e.g. ``f"renamed to **{md_escape(name)}**"``.

    It ALSO entity-encodes the private-use sentinel brackets ``⟦`` / ``⟧`` (as ``&#10214;`` / ``&#10215;``,
    which still render as the original glyphs): otherwise a user value literally containing ``⟦emoji:5:x⟧``
    would survive to the send boundary and :func:`md_to_html` would rewrite it to a real ``<tg-emoji>`` with an
    id the bot can't use — Telegram then rejects the whole message (``can't parse entities``), so e.g. a file
    named ``⟦emoji:5:x⟧`` would make that user's file-list send fail. Encoding the brackets makes the
    :func:`custom_emoji` sentinel un-forgeable from any user value (only author-side ``custom_emoji`` output,
    which never passes through here, can emit a live sentinel).
    """
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    value = value.replace("`", "&#96;").replace("*", "&#42;").replace("_", "&#95;")
    return value.replace("⟦", "&#10214;").replace("⟧", "&#10215;")


def custom_emoji(emoji_id: str, glyph: str) -> str:
    """Emit a send-safe sentinel for a Telegram custom emoji, or the plain ``glyph`` when the id is unusable.

    Returns the ``⟦emoji:<id>:<glyph>⟧`` sentinel :func:`md_to_html` rewrites to ``<tg-emoji emoji-id="<id>">
    <glyph></tg-emoji>`` at the send boundary — the ONLY way branded custom emoji survives the markup dialect's
    ``<`` / ``>`` escape while keeping the balance invariant. ``emoji_id`` MUST be a bare integer document id (a
    non-digit id is rejected → plain glyph fallback), so no unvalidated value can reach the tag attribute. ``glyph``
    is the mandatory Telegram fallback char shown to non-premium viewers; it is emitted verbatim (callers pass a
    literal ✅/❌).
    """
    if not (emoji_id.isascii() and emoji_id.isdigit()):  # ASCII-strict: ``str.isdigit()`` alone accepts non-ASCII
        return glyph  # digits (٥, ²) that ``\d`` would also match — reject them so only a bare ASCII id is emitted
    return f"{_CE_OPEN}{emoji_id}:{glyph}{_CE_CLOSE}"


# ─────────────────────────────── system-wide emoji → branded custom emoji ───────────────────────────────
#
# :func:`convert_emoji` runs at the ONE send boundary (``_HtmlMarkupBot.__call__``), BEFORE :func:`md_to_html`,
# so EVERY emoji glyph in outgoing ``text`` / ``caption`` becomes a branded custom emoji with zero per-call-site
# edits. It emits the SAME ``⟦emoji:<id>:<glyph>⟧`` sentinel :func:`custom_emoji` does, so the branding still flows
# through the single balanced :func:`md_to_html` → ``<tg-emoji>`` path (the load-bearing balance invariant holds).


# Skin-tone modifiers (Fitzpatrick U+1F3FB–U+1F3FF). No base glyph carries one, so a base emoji (👍) immediately
# followed by a modifier (👍🏽) can only ever match its UN-modified core, leaving a dangling swatch — visible
# corruption. A negative lookahead makes the matcher DECLINE such a match, so the whole modified emoji stays plain
# (never split). ``re.escape`` is not needed inside a char-class range of literal scalars.
_SKIN_TONE_LOOKAHEAD = r"(?![\U0001F3FB-\U0001F3FF])"


@functools.lru_cache(maxsize=1)
def _emoji_pattern() -> re.Pattern[str] | None:
    """Compile ONCE a single alternation of every base glyph, longest-first (greedy), or ``None`` on empty base.

    :func:`app.presentation.bot.emoji_base.base_glyphs` returns the keys sorted longest-first, so ``|``-joining their
    ``re.escape``'d forms yields a pattern that prefers the widest cluster — a ZWJ family (👨‍👩‍👧) or a VS16 pair
    (⚠️) is matched as ONE unit and never split into its sub-glyphs (the corruption a naive per-char scan causes).
    A trailing skin-tone negative lookahead declines a match immediately followed by a Fitzpatrick modifier (👍🏽),
    so a modified emoji the base does not carry stays whole+plain instead of being split into 👍 + a dangling swatch.
    Compiled and cached at module level: the regex is built exactly once (keyed off the cached base), so the
    per-message cost is just the match, O(len(text)). Returns ``None`` when the base is empty (malformed / missing)
    so the converter degrades to a no-op instead of compiling an empty alternation."""
    glyphs = base_glyphs()
    if not glyphs:
        return None
    # ``re.escape`` each glyph — an emoji can contain no regex metacharacters today, but escaping is defence in
    # depth (a future pack could add a keycap ``*️⃣`` / ``#️⃣`` whose leading ``*`` / ``#`` are regex-special).
    return re.compile("(?:" + "|".join(re.escape(g) for g in glyphs) + ")" + _SKIN_TONE_LOOKAHEAD)


# Split outgoing text on any ALREADY-PRESENT ``⟦emoji:<id>:<glyph>⟧`` sentinel so the converter never re-brands a
# glyph that an author-side ``custom_emoji`` (e.g. ``_flag_mark``'s ✅/❌) already wrapped — double-wrapping would
# nest ``⟦emoji:… ⟦emoji:…⟧ …⟧`` and corrupt the send. ``re.split`` with a capturing group keeps the sentinels in
# the result list (at odd indices) so they pass through verbatim while only the plain segments are converted.
_SENTINEL_SPLIT = re.compile(r"(⟦emoji:\d+:.+?⟧)", re.ASCII)


def _brand_match(match: re.Match[str]) -> str:
    """Replace one matched emoji glyph with its branded sentinel, or leave it plain when the base has no id.

    ``resolve_emoji_id`` is VS16-tolerant (⭐ ↔ ⭐️), and :func:`custom_emoji` validates the id (a non-digit / empty
    id → plain glyph). Any glyph the base cannot resolve stays plain — the converter is graceful by construction, so
    an uncovered emoji is simply passed through unchanged (never dropped, never crashed)."""
    glyph = match.group(0)
    emoji_id = resolve_emoji_id(glyph)
    if not emoji_id:
        return glyph  # uncovered — leave the plain glyph (graceful)
    return custom_emoji(emoji_id, glyph)  # ⟦emoji:<id>:<glyph>⟧ sentinel → <tg-emoji> at the send boundary


def convert_emoji(text: str) -> str:
    """Brand EVERY covered emoji in ``text`` as a custom-emoji sentinel (system-wide, at the send boundary).

    Called BEFORE :func:`md_to_html`, so the ``⟦emoji:…⟧`` sentinels it emits are rewritten to balanced
    ``<tg-emoji>`` tags along the single send path. Multi-codepoint safety comes from the longest-first alternation
    (:func:`_emoji_pattern`): ZWJ sequences, VS16 pairs, skin-tone modifiers, keycaps and flags each match as one
    unit. Already-branded sentinels (from ``_flag_mark`` / a direct :func:`custom_emoji` call) are preserved
    verbatim (never re-wrapped). A missing / malformed base, or an emoji the base does not carry, degrades to the
    plain glyph — this function never raises, so it can never break a send. The caller gates it on
    ``settings.bot_use_custom_emoji`` (the global kill-switch)."""
    pattern = _emoji_pattern()
    if pattern is None:
        return text  # empty/malformed base — no conversion (plain glyphs everywhere)
    # Convert only the segments OUTSIDE an existing sentinel, so an already-branded ✅/❌ is not double-wrapped.
    parts = _SENTINEL_SPLIT.split(text)
    for i in range(0, len(parts), 2):  # even indices are plain text; odd indices are intact sentinels
        parts[i] = pattern.sub(_brand_match, parts[i])
    return "".join(parts)


def _wrap_blockquote(match: re.Match[str]) -> str:
    """Turn a run of ``>>> `` marker lines into one balanced ``<blockquote expandable>`` … ``</blockquote>``.

    Strips the ``>>> `` marker from each line and joins the bodies with newlines. Emits exactly one open and one
    close tag per run so the balance invariant :func:`md_to_html` guarantees is never broken (a broken tag crashes
    the send). Any trailing newline the run captured is re-appended AFTER the close tag so surrounding layout is
    preserved.
    """
    block = match.group(0)
    trailing = "\n" if block.endswith("\n") else ""
    lines = [line[len(_BLOCKQUOTE_MARKER_ESCAPED) :] for line in block.rstrip("\n").split("\n")]
    return f"<blockquote expandable>{chr(10).join(lines)}</blockquote>{trailing}"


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

    # 3. Rewrite the ``⟦emoji:<id>:<glyph>⟧`` sentinel to a balanced ``<tg-emoji>`` tag. Done AFTER the ``<``/``>``
    #    escape so the tag we emit is the only raw markup; ``<id>`` is digits-only (custom_emoji validated it).
    text = _CUSTOM_EMOJI.sub(r'<tg-emoji emoji-id="\1">\2</tg-emoji>', text)

    # 4. Wrap contiguous ``>>> `` lines in a single expandable blockquote. Done LAST so the inner ``**``/``__``/
    #    `` ` `` markup already converted to balanced ``<b>``/``<i>``/``<code>`` (and any tg-emoji) is preserved.
    text = _BLOCKQUOTE_RUN.sub(_wrap_blockquote, text)
    return text
