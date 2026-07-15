"""Unit tests for ``app.tgbot.markup.md_to_html`` — the central Markdown→HTML converter.

Motivation: the bot ran in legacy ``Markdown`` parse mode, where command names like ``/logout_all`` /
``/newfolder`` (a literal ``_``) are read as an unclosed italic and rejected with ``can't parse entities``.
This broke ``/help`` live. The bot now runs in HTML mode and every outgoing text is passed through
``md_to_html``; these tests pin the conversion, especially that lone ``_`` in command names stays literal
and never produces an unclosed tag, and that interpolated user content is HTML-escaped.
"""

import re

import pytest

from app.tgbot.markup import md_escape, md_to_html


def _assert_balanced_tags(html: str) -> None:
    """Every ``<b>``/``<i>``/``<code>`` open tag has a matching close, in order (no unclosed entity)."""
    stack: list[str] = []
    for m in re.finditer(r"</?(b|i|code)>", html):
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
