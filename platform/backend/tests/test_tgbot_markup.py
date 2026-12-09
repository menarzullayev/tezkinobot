"""Unit tests for ``app.presentation.bot.markup.md_to_html`` — the central Markdown→HTML converter.

Motivation: the bot ran in legacy ``Markdown`` parse mode, where command names like ``/logout_all`` /
``/newfolder`` (a literal ``_``) are read as an unclosed italic and rejected with ``can't parse entities``.
This broke ``/help`` live. The bot now runs in HTML mode and every outgoing text is passed through
``md_to_html``; these tests pin the conversion, especially that lone ``_`` in command names stays literal
and never produces an unclosed tag, and that interpolated user content is HTML-escaped.
"""

import re

import pytest

from app.presentation.bot.markup import custom_emoji, md_escape, md_to_html

# Tags the send-boundary converter is allowed to emit — the balance invariant must hold across ALL of them
# (a broken <blockquote>/<tg-emoji> crashes the send exactly like a broken <b>).
_BALANCE_TAGS = "b|i|code|blockquote|tg-emoji"


def _assert_balanced_tags(html: str) -> None:
    """Every open tag the converter emits has a matching close, in order (no unclosed entity)."""
    stack: list[str] = []
    for m in re.finditer(rf"</?({_BALANCE_TAGS})(?:\s[^>]*)?>", html):
        tag = m.group(1)
        if m.group(0).startswith("</"):
            assert stack and stack[-1] == tag, f"unbalanced </{tag}> in: {html!r}"
            stack.pop()
        else:
            stack.append(tag)
    assert not stack, f"unclosed tags {stack} in: {html!r}"


def test_bold_becomes_b_tag():
    assert md_to_html("**Welcome**") == "<b>Welcome</b>"


def test_code_becomes_code_tag():
    assert md_to_html("`ABC123`") == "<code>ABC123</code>"


def test_italic_becomes_i_tag():
    assert md_to_html("__(Expires in 5 minutes)__") == "<i>(Expires in 5 minutes)</i>"


def test_logout_all_lone_underscore_stays_literal():
    # The single ``_`` in the command name must NOT be italicised and must not crash / produce a tag.
    out = md_to_html("• /logout_all - Invalidate all active sessions")
    assert out == "• /logout_all - Invalidate all active sessions"
    assert "<i>" not in out
    _assert_balanced_tags(out)


def test_command_name_inside_code_span():
    # ``/newfolder <name>`` — the ``<name>`` placeholder must be escaped, ``_`` in the command left alone.
    out = md_to_html("/newfolder `<name>` - Create a folder")
    assert out == "/newfolder <code>&lt;name&gt;</code> - Create a folder"
    _assert_balanced_tags(out)


def test_angle_brackets_in_code_are_escaped():
    assert md_to_html("/file `<id>`") == "/file <code>&lt;id&gt;</code>"


def test_interpolated_filename_with_special_chars_is_safe():
    # Handlers interpolate file names into ``**{name}**`` / ``\`{name}\```; markup must not leak from them.
    name = "Tom & Jerry <script>.mp4"
    out = md_to_html(f"✅ File renamed to **{name}**")
    assert out == "✅ File renamed to <b>Tom &amp; Jerry &lt;script&gt;.mp4</b>"
    assert "<script>" not in out  # the raw tag never survives
    _assert_balanced_tags(out)


def test_bold_and_code_together():
    out = md_to_html("🆔 File ID: `12` — **saved**")
    assert out == "🆔 File ID: <code>12</code> — <b>saved</b>"
    _assert_balanced_tags(out)


def test_help_text_roundtrips_to_valid_html():
    # A representative slice of the real /help body: bold headers, code placeholders, and command names
    # with underscores all in one string. The whole thing must yield balanced HTML.
    help_slice = (
        "📖 **Tezkino Help**\n\n"
        "**General:**\n"
        "• /start - Welcome message\n"
        "• /logout_all - Invalidate all active sessions\n\n"
        "• /file `<id>` - Manage a specific file\n"
        "• /newfolder `<name>` - Create a folder\n"
        "• /deletefolder `<name>` - Delete a folder\n"
    )
    out = md_to_html(help_slice)
    _assert_balanced_tags(out)
    # Command underscores survive verbatim; angle-bracket placeholders are escaped.
    assert "/logout_all" in out
    assert "/deletefolder" in out
    assert "&lt;id&gt;" in out
    assert "<b>Tezkino Help</b>" in out
    assert "<i>" not in out  # no accidental italics from lone underscores


def test_ampersand_escaped_before_entity_injection():
    # ``&`` must escape first so we never double-escape the ``&`` introduced by ``<``/``>`` escaping.
    assert md_to_html("A & <b>") == "A &amp; &lt;b&gt;"


def test_empty_string():
    assert md_to_html("") == ""


# ─────────────────────────── md_escape: interpolation-site safety (S1) ───────────────────────────
#
# md_to_html alone is NOT enough: it runs the marker regexes over the WHOLE assembled string, so a
# user-chosen name containing markers (`` ` `` `*` `_`) would cross-pair with the author's markers and
# emit overlapping / unbalanced tags → Telegram `can't parse entities`. md_escape neutralises the
# metacharacters in user values AT THE INTERPOLATION SITE (before concatenation), so they render literally
# and can never pair. These tests drive the real author templates with hostile user values and assert the
# final HTML (after md_to_html at the send boundary) is balanced with the author's own markup intact.


# Author templates that wrap a user-controlled value (mirrors the handler strings verbatim).
def _t_rename_file(name: str) -> str:
    return f"✅ File renamed to **{md_escape(name)}**"


def _t_code_span(name: str) -> str:
    return f"✏️ **Rename File**\n\nCurrent name: `{md_escape(name)}`\n__(or send /cancel to abort)__"


def _t_folder_bold(name: str) -> str:
    return f"❌ Folder **{md_escape(name)}** already exists."


def _t_myfiles_row(name: str) -> str:
    return f"📁 **Your Recent Files:**\n\n🎬 `12` | {md_escape(name)}\n   └ 3 MB\n\n💡 Use /file <id>"


_HOSTILE_NAMES = [
    "**`**`**",  # the reviewer's fuzz proof — would render <b><code></b></code>** unbalanced
    "`**`**`",  # code marker crossing into bold
    "a__b__",  # user italic pair
    "a`b`c",  # user code pair
    "<b>x</b>",  # literal HTML tag as a filename
    "_x_",  # single-underscore pair
    "*x*",  # single-star run
    "**bold**",  # user tries to inject bold
    "Tom & Jerry <hax>.mkv",  # ampersand + angle brackets
    "____",  # four bare underscores
    "``````",  # six bare backticks
    "normal_file.mp4",  # benign name with one underscore (must survive, not italicise)
]


@pytest.mark.parametrize("name", _HOSTILE_NAMES)
@pytest.mark.parametrize("template", [_t_rename_file, _t_code_span, _t_folder_bold, _t_myfiles_row])
def test_hostile_interpolated_value_stays_balanced(template, name):
    out = md_to_html(template(name))
    _assert_balanced_tags(out)
    # No user-supplied ``<...>`` may survive as a real tag — only the author's b/i/code tags are allowed.
    assert not re.search(r"<(?!/?(?:b|i|code)>)", out), out


def test_fuzz_proof_neutralises_user_markers_keeps_author_bold():
    # The exact reviewer case: name = **`**`** inside an author **...** wrapper.
    out = md_to_html(_t_rename_file("**`**`**"))
    _assert_balanced_tags(out)
    # Exactly one author bold pair; the user's markers survive as inert HTML entities, not tags.
    assert out.count("<b>") == 1 and out.count("</b>") == 1
    assert "&#42;" in out and "&#96;" in out
    assert "<code>" not in out  # the user backtick did NOT open a code span


def test_benign_underscore_name_not_italicised():
    out = md_to_html(_t_rename_file("normal_file.mp4"))
    _assert_balanced_tags(out)
    assert "<i>" not in out
    assert "&#95;" in out  # the underscore is neutralised, so it can't pair with anything


def test_md_escape_leaves_db_value_faithful_at_display_only():
    # md_escape does not mutate the stored value — it is applied only when rendering. The entity output
    # renders back to the original glyph in Telegram, so display is faithful too.
    assert md_escape("a`b*c_d") == "a&#96;b&#42;c&#95;d"
    assert md_escape("Tom & Jerry <x>") == "Tom &amp; Jerry &lt;x&gt;"


def test_md_escape_entities_survive_md_to_html():
    # md_to_html must NOT double-escape the ``&`` in the entities md_escape produced.
    escaped = md_escape("a_b")  # -> "a&#95;b"
    out = md_to_html(f"link: {escaped}")
    assert out == "link: a&#95;b"  # &#95; preserved, not turned into &amp;#95;


def test_jwt_url_with_underscores_does_not_break_adjacent_italic():
    # funnel /web: a bare JWT URL (base64url → contains ``_``) sat next to the author's __(...)__ italic.
    # Without md_escape the URL underscores cross-paired with the author italic and broke the send.
    jwt_url = "https://x/auth?token=eyJhbGc.iOiJIUzI1_NiIsInR5.abc_def_ghi"
    out = md_to_html(f"👉 {md_escape(jwt_url)}\n\n__(Link expires in 15 minutes)__")
    _assert_balanced_tags(out)
    assert out.count("<i>") == 1 and out.count("</i>") == 1  # author italic intact, exactly once
    assert "&#95;" in out  # URL underscores neutralised


# ─────────────────────────────── expandable blockquote (>>> marker) ───────────────────────────────


def test_blockquote_run_becomes_one_expandable_block():
    # The /getme technical view: a run of ``>>> `` lines collapses to ONE balanced <blockquote expandable>.
    out = md_to_html("Header\n>>> line a\n>>> line b\nFooter")
    assert out == "Header\n<blockquote expandable>line a\nline b</blockquote>\nFooter"
    _assert_balanced_tags(out)


def test_blockquote_preserves_inner_markup():
    # ``**bold**`` / `` `code` `` inside the quoted lines still converts (blockquote wraps AFTER marker conversion).
    out = md_to_html(">>> ✅ `can_join_groups`\n>>> **on**")
    assert "<code>can_join_groups</code>" in out
    assert "<b>on</b>" in out
    assert out.count("<blockquote expandable>") == 1 and out.count("</blockquote>") == 1
    _assert_balanced_tags(out)


def test_blockquote_marker_not_leaked_as_escaped_gt():
    # The ``>>> `` marker must be consumed — no ``&gt;&gt;&gt;`` may leak into the output.
    out = md_to_html(">>> only line")
    assert "&gt;" not in out
    assert out == "<blockquote expandable>only line</blockquote>"


def test_lone_gt_line_is_not_a_blockquote():
    # A single ``>`` (Markdown quote) escapes to ``&gt;`` and must NOT start a blockquote — only ``>>> `` does.
    out = md_to_html("> just a greater-than")
    assert "<blockquote" not in out
    assert out == "&gt; just a greater-than"


def test_blockquote_hostile_value_stays_escaped_and_balanced():
    # An interpolated hostile value inside a quoted line must be md_escape'd; the block stays balanced.
    out = md_to_html(f">>> value: {md_escape('**x** <b>y</b> `z`')}")
    _assert_balanced_tags(out)
    assert out.count("<blockquote expandable>") == 1 and out.count("</blockquote>") == 1
    assert "<b>" not in out and "<code>" not in out  # the user's markers did NOT open tags
    assert "&#42;&#42;x&#42;&#42;" in out and "&lt;b&gt;y&lt;/b&gt;" in out


# ─────────────────────────────── custom emoji (⟦emoji:id:glyph⟧ sentinel) ───────────────────────────────


def test_custom_emoji_valid_id_becomes_tg_emoji_tag():
    sentinel = custom_emoji("5368324170671202286", "✅")
    out = md_to_html(f"flag: {sentinel}")
    assert out == 'flag: <tg-emoji emoji-id="5368324170671202286">✅</tg-emoji>'
    _assert_balanced_tags(out)


def test_custom_emoji_non_digit_id_falls_back_to_plain_glyph():
    # A non-numeric id is rejected at the sentinel stage → plain glyph, so an invalid id is NEVER emitted.
    assert custom_emoji("not-a-number", "✅") == "✅"
    assert custom_emoji("", "❌") == "❌"
    out = md_to_html(f"flag: {custom_emoji('nope', '❌')}")
    assert out == "flag: ❌"
    assert "<tg-emoji" not in out


def test_custom_emoji_inside_blockquote_stays_balanced():
    out = md_to_html(f">>> {custom_emoji('42', '✅')} ok\n>>> plain")
    _assert_balanced_tags(out)
    assert out.count("<blockquote expandable>") == 1 and out.count("</blockquote>") == 1
    assert '<tg-emoji emoji-id="42">✅</tg-emoji>' in out


def test_user_value_cannot_forge_custom_emoji_sentinel():
    # A user value literally containing the ⟦emoji:…⟧ sentinel (e.g. a filename) must NOT become a real
    # <tg-emoji> with an id the bot can't use (which would make that user's whole message fail to send).
    # md_escape entity-encodes the sentinel brackets so it renders as literal text.
    hostile = md_escape("⟦emoji:5:x⟧")
    out = md_to_html(f"file: {hostile}")
    assert "<tg-emoji" not in out  # sentinel neutralised — never a live tag
    assert 'emoji-id="5"' not in out
    assert "&#10214;" in out and "&#10215;" in out  # brackets survive as their glyphs (render literally)
    _assert_balanced_tags(out)


def test_custom_emoji_rejects_non_ascii_digit_id():
    # ``str.isdigit()`` accepts non-ASCII digits (arabic-indic ٥, superscript ²) that ``\d`` also matches;
    # the ASCII-strict guard rejects them so only a bare ASCII document id can ever reach the tag attribute.
    assert custom_emoji("٥", "✅") == "✅"  # arabic-indic five
    assert custom_emoji("²", "✅") == "✅"  # superscript two
    assert custom_emoji("123", "✅").startswith("⟦emoji:123:")  # ASCII digits still work
