"""System-wide branded-emoji conversion — the send-boundary text converter + button-icon branding.

The bot renders EVERY emoji (message text + inline/reply-keyboard buttons) as a branded (premium) custom emoji,
implemented at the ONE send boundary (``app.presentation.bot._HtmlMarkupBot.__call__``) so no per-call-site edits are needed:

  * ``markup.convert_emoji`` rewrites each covered glyph in outgoing text to the ``⟦emoji:<id>:<glyph>⟧`` sentinel
    that ``md_to_html`` turns into a balanced ``<tg-emoji>`` tag (the load-bearing HTML-balance invariant must hold);
  * ``_brand_button`` / ``_brand_markup`` move a covered LEADING button emoji into ``icon_custom_emoji_id`` and strip
    it from the label.

These tests pin: multi-codepoint safety (VS16 ⚠️, ZWJ 👨‍👩‍👧, skin-tone 👍🏽, keycap 1️⃣), the toggle kill-switch,
no double-wrapping an existing sentinel, that author markup + balance survive, and the button-icon rewrite.
"""

import re

from aiogram.types import (
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from app.presentation.bot import _brand_button, _brand_markup
from app.presentation.bot.emoji_base import base_glyphs, resolve_emoji_id
from app.presentation.bot.markup import convert_emoji, custom_emoji, md_to_html

# Tags the send-boundary converter may emit — balance must hold across all of them (a broken tag crashes the send).
_BALANCE_TAGS = "b|i|code|blockquote|tg-emoji"


def _assert_balanced(html: str) -> None:
    """Every open tag has a matching close, in order (the send-boundary balance invariant)."""
    stack: list[str] = []
    for m in re.finditer(rf"</?({_BALANCE_TAGS})(?:\s[^>]*)?>", html):
        tag = m.group(1)
        if m.group(0).startswith("</"):
            assert stack and stack[-1] == tag, f"unbalanced </{tag}> in {html!r}"
            stack.pop()
        else:
            stack.append(tag)
    assert not stack, f"unclosed {stack} in {html!r}"


def _send(text: str) -> str:
    """The real send-boundary pipeline for TEXT: convert_emoji (branding) then md_to_html (→ balanced HTML)."""
    return md_to_html(convert_emoji(text))


# ─────────────────────────────── text converter: covered / uncovered / multi-codepoint ───────────────────────────────


def test_simple_check_becomes_tg_emoji():
    # A plain ✅ brands to a balanced <tg-emoji> carrying its resolved id, with the glyph as the fallback char.
    eid = resolve_emoji_id("✅")
    assert eid  # sanity: the base carries ✅
    html = _send("✅ done")
    assert html == f'<tg-emoji emoji-id="{eid}">✅</tg-emoji> done'
    _assert_balanced(html)


def test_vs16_emoji_converts_as_one_unit():
    # ⚠️ = U+26A0 U+FE0F. It must brand as ONE unit (not the bare ⚠ then a stray VS16), and resolve to an id.
    eid = resolve_emoji_id("⚠️")
    assert eid
    html = _send("⚠️ warning")
    assert html == f'<tg-emoji emoji-id="{eid}">⚠️</tg-emoji> warning'
    _assert_balanced(html)


def test_vs16_toggled_form_resolves_to_same_id():
    # The base stores ⚠️ (with VS16); a message carrying the bare ⚠ (no VS16) must still brand — the alternation
    # includes both forms and resolve_emoji_id is VS16-tolerant, so both map to the SAME id.
    with_vs16 = resolve_emoji_id("⚠️")
    assert resolve_emoji_id("⚠") == with_vs16  # bare form resolves via the VS16 toggle
    html = _send("⚠ warning")  # bare form in the message
    assert f'emoji-id="{with_vs16}"' in html
    assert "<tg-emoji" in html
    _assert_balanced(html)


def test_zwj_sequence_never_split():
    # A ZWJ family 👨‍👩‍👧 (U+1F468 200D U+1F469 200D U+1F467) must stay intact — either branded as one whole
    # cluster or left whole, but NEVER split into 👨 + 👩 + 👧 (the corruption a per-char scan causes).
    family = "\U0001f468‍\U0001f469‍\U0001f467"
    html = _send(f"{family} home")
    _assert_balanced(html)
    eid = resolve_emoji_id(family)
    if eid:
        # Branded as ONE unit: the whole cluster is the tag body, and no sub-glyph leaks as a separate tag/plain char.
        assert f'<tg-emoji emoji-id="{eid}">{family}</tg-emoji>' in html
        assert html.count("<tg-emoji") == 1
    else:
        assert family in html  # left whole and plain (still not split)


def test_skin_tone_emoji_stays_whole_and_plain():
    # 👍🏽 = 👍 + a Fitzpatrick modifier. The base carries 👍 but NOT 👍🏽, so branding the bare 👍 would leave a
    # dangling swatch. The skin-tone lookahead declines the match → the whole 👍🏽 stays plain (never split).
    html = _send("👍🏽 nice")
    assert html == "👍🏽 nice"  # untouched — no tag, no split
    assert "<tg-emoji" not in html
    _assert_balanced(html)


def test_keycap_converts_as_one_unit():
    # 1️⃣ = U+0031 U+FE0F U+20E3. A bare ASCII "1" must NOT match (the alternation key includes the keycap combiner),
    # so the digit is safe and the keycap brands as one unit.
    eid = resolve_emoji_id("1️⃣")
    assert eid
    html = _send("1️⃣ first and the number 1 alone")
    assert f'<tg-emoji emoji-id="{eid}">1️⃣</tg-emoji>' in html
    # The lone ASCII digit "1" later in the string is untouched (not branded, not part of a keycap).
    assert "number 1 alone" in html
    _assert_balanced(html)


def test_uncovered_glyph_stays_plain():
    # A glyph the base does not carry must stay a plain glyph (graceful) — never dropped, never crashed.
    glyph = _first_uncovered_glyph()
    html = _send(f"{glyph} mystery")
    assert glyph in html
    assert "<tg-emoji" not in html
    _assert_balanced(html)


def _first_uncovered_glyph() -> str:
    """A single-scalar emoji the base does NOT carry (for the uncovered-path test). Falls back to a rare glyph."""
    for candidate in ("🫙", "🫎", "🫏", "🪿", "🩼"):  # recent Unicode additions unlikely to be in the base
        if resolve_emoji_id(candidate) is None:
            return candidate
    return "🫙"


# ─────────────────────────────── author markup + balance survive branding ───────────────────────────────


def test_author_markup_and_balance_survive():
    # bold / code / an emoji all in one message — every tag balanced, markup intact, emoji branded.
    html = _send("**Title** ✅ `code` ❌")
    _assert_balanced(html)
    assert "<b>Title</b>" in html and "<code>code</code>" in html
    assert html.count("<tg-emoji") == 2  # both ✅ and ❌ branded


def test_emoji_inside_blockquote_stays_balanced():
    # The /getme technical view: a ✅ inside a ``>>> `` blockquote line still brands and the block stays balanced.
    html = _send(">>> ✅ `can_join_groups`\n>>> plain line")
    _assert_balanced(html)
    assert html.count("<blockquote expandable>") == 1 and html.count("</blockquote>") == 1
    assert "<tg-emoji" in html
    assert "<code>can_join_groups</code>" in html


def test_hostile_filename_with_emoji_stays_balanced():
    # A branded emoji sitting next to interpolated hostile user markup must not break balance.
    from app.presentation.bot.markup import md_escape

    html = _send(f"✅ Renamed to **{md_escape('**`x`**')}**")
    _assert_balanced(html)
    assert html.count("<b>") == 1 and html.count("</b>") == 1
    assert "<tg-emoji" in html
    # No stray user tag survived — only the allowed b/i/code/tg-emoji tags (tg-emoji carries an emoji-id attribute).
    assert not re.search(r"<(?!/?(?:b|i|code|tg-emoji)(?:\s[^>]*)?>)", html), html


# ─────────────────────────────── toggle kill-switch + no double-wrap ───────────────────────────────


def test_toggle_off_means_zero_tg_emoji():
    # The global kill-switch: when off, the send boundary skips convert_emoji entirely, so md_to_html on the RAW
    # text yields plain glyphs and zero <tg-emoji>. (The boundary gates the call; here we assert md_to_html alone.)
    html = md_to_html("✅ done ❌ ⚠️ 👍")  # NO convert_emoji step, mirroring the toggle-off path
    assert "<tg-emoji" not in html
    assert "✅" in html and "❌" in html and "⚠️" in html and "👍" in html


def test_no_double_wrap_when_sentinel_already_present():
    # An author-side custom_emoji sentinel (e.g. _flag_mark's ✅) must NOT be re-branded into a nested sentinel.
    already = custom_emoji("123", "✅")  # ⟦emoji:123:✅⟧
    out = convert_emoji(f"pre {already} post")
    assert out == f"pre {already} post"  # sentinel preserved verbatim, its inner ✅ NOT re-wrapped
    assert out.count("⟦emoji:") == 1  # exactly the one existing sentinel — no nesting
    html = md_to_html(out)
    assert html == 'pre <tg-emoji emoji-id="123">✅</tg-emoji> post'
    _assert_balanced(html)


def test_sentinel_and_plain_emoji_mixed():
    # A message with BOTH an already-branded sentinel and a plain emoji: the sentinel is preserved, the plain one
    # is branded, and no nesting occurs.
    already = custom_emoji("123", "✅")
    out = convert_emoji(f"{already} and ❌")
    assert already in out  # preserved
    assert out.count("⟦emoji:") == 2  # the existing one + the newly branded ❌
    _assert_balanced(md_to_html(out))


def test_empty_and_plain_text_unchanged():
    assert convert_emoji("") == ""
    assert convert_emoji("no emoji here at all") == "no emoji here at all"


# ─────────────────────────────── button-icon branding (icon_custom_emoji_id) ───────────────────────────────


def test_button_leading_emoji_moves_to_icon_and_strips_text():
    eid = resolve_emoji_id("🔄")
    assert eid
    btn = InlineKeyboardButton(text="🔄 Yangilash", callback_data="getme:refresh")
    branded = _brand_button(btn)
    assert branded.text == "Yangilash"  # leading emoji + one space stripped
    assert branded.icon_custom_emoji_id == eid
    assert branded.callback_data == "getme:refresh"  # action preserved
    assert branded is not btn  # rebuilt immutably


def test_button_uncovered_leading_emoji_unchanged():
    # A skin-tone-modified emoji the base can't fully cover stays plain in the label, no icon.
    btn = InlineKeyboardButton(text="👍🏽 Ok", callback_data="x")
    branded = _brand_button(btn)
    assert branded is btn  # untouched
    assert branded.text == "👍🏽 Ok"
    assert branded.icon_custom_emoji_id is None


def test_button_no_emoji_unchanged():
    btn = InlineKeyboardButton(text="Yangilash", callback_data="x")
    branded = _brand_button(btn)
    assert branded is btn
    assert branded.icon_custom_emoji_id is None


def test_button_emoji_only_label_kept_plain():
    # An emoji-ONLY label (no words) must NOT be moved to the icon — that would blank text="" and Telegram
    # rejects it (BUTTON_TEXT_INVALID). Keep the plain glyph as the label instead.
    btn = InlineKeyboardButton(text="🔄", callback_data="x")
    branded = _brand_button(btn)
    assert branded is btn  # unchanged
    assert branded.text == "🔄" and branded.icon_custom_emoji_id is None


def test_button_copytext_keeps_copy_action():
    eid = resolve_emoji_id("📎")
    assert eid
    btn = InlineKeyboardButton(text="📎 ID nusxa", copy_text=CopyTextButton(text="8763361632"))
    branded = _brand_button(btn)
    assert branded.text == "ID nusxa"
    assert branded.icon_custom_emoji_id == eid
    assert branded.copy_text is not None and branded.copy_text.text == "8763361632"  # copy action intact
    assert branded.callback_data is None


def test_button_url_and_webapp_keep_action():
    url_btn = InlineKeyboardButton(text="🎬 Ochish", url="https://library.example/p")
    b1 = _brand_button(url_btn)
    assert b1.text == "Ochish" and b1.icon_custom_emoji_id and b1.url == "https://library.example/p"

    wa_btn = InlineKeyboardButton(text="🎬 App", web_app=WebAppInfo(url="https://app.example"))
    b2 = _brand_button(wa_btn)
    assert b2.text == "App" and b2.icon_custom_emoji_id and b2.web_app is not None
    assert b2.web_app.url == "https://app.example"


def test_button_vs16_leading_resolves():
    # A leading ⚠️ (or its bare form) resolves to the same id and is moved to the icon.
    eid = resolve_emoji_id("⚠️")
    b1 = _brand_button(InlineKeyboardButton(text="⚠️ Ogoh", callback_data="x"))
    b2 = _brand_button(InlineKeyboardButton(text="⚠ Ogoh", callback_data="x"))
    assert b1.icon_custom_emoji_id == eid and b1.text == "Ogoh"
    assert b2.icon_custom_emoji_id == eid and b2.text == "Ogoh"


def test_reply_keyboard_button_branded():
    eid = resolve_emoji_id("🔄")
    kb = _brand_button(KeyboardButton(text="🔄 Yangilash"))
    assert kb.text == "Yangilash" and kb.icon_custom_emoji_id == eid


def test_brand_markup_inline_rebuilds_only_changed_rows():
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Yangilash", callback_data="r"),
                InlineKeyboardButton(text="No emoji", callback_data="n"),
            ]
        ]
    )
    branded = _brand_markup(markup)
    assert branded is not markup  # at least one button changed → new markup object
    flat = [b for row in branded.inline_keyboard for b in row]
    refresh = next(b for b in flat if b.callback_data == "r")
    plain = next(b for b in flat if b.callback_data == "n")
    assert refresh.text == "Yangilash" and refresh.icon_custom_emoji_id
    assert plain.text == "No emoji" and plain.icon_custom_emoji_id is None


def test_brand_markup_no_change_returns_original():
    # A keyboard whose buttons have no covered leading emoji is returned unchanged (identity), so the send boundary
    # skips a redundant reply_markup update.
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Plain", callback_data="x")]])
    assert _brand_markup(markup) is markup


def test_brand_markup_reply_keyboard():
    markup = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="🔄 Yangilash")]])
    branded = _brand_markup(markup)
    assert branded is not markup
    assert branded.keyboard[0][0].text == "Yangilash"
    assert branded.keyboard[0][0].icon_custom_emoji_id


# ─────────────────────────────── base / resolver invariants ───────────────────────────────


def test_base_glyphs_sorted_longest_first():
    glyphs = base_glyphs()
    assert glyphs  # the base is non-empty
    lengths = [len(g) for g in glyphs]
    assert lengths == sorted(lengths, reverse=True)  # longest-first (greedy alternation depends on this)


def test_the_three_swapped_glyphs_resolve():
    # Part C: the /getme glyphs swapped to covered near-equivalents must resolve (so /getme is fully premium).
    assert resolve_emoji_id("🗃")  # was 🗄 (absent) — Baza/health line
    assert resolve_emoji_id("📎")  # was 📋 (absent) — Copy-id button
    assert resolve_emoji_id("📝")  # was 🧾 (absent) — Set-commands button
