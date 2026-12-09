# System-wide branded (premium) emoji

The Tezkino bot renders **every** emoji — in message text/captions AND on inline/reply-keyboard buttons — as a
branded (premium) Telegram custom emoji. It is implemented at the **single send boundary**
(`app/presentation/bot/__init__.py` → `_HtmlMarkupBot.__call__`), so no handler / call site needs any change: authors keep
writing plain glyphs (`✅`, `⚠️`, `🔄 Yangilash`) and the wire payload carries the branded `<tg-emoji>` / button
icon. Requires the bot owner to have Telegram Premium (they do); non-premium viewers automatically see the plain
fallback glyph.

## The branded base

- `app/presentation/bot/emoji_base.json` — a prioritized base of **1149 glyphs** across four packs
  (`TgAndroidIcons` > `tgmacicons` > `RestrictedEmoji` > `nowemoji`). Shape: `{priority:[...],
  packs:{pack:{glyph:id}}}`. Adding a pack is a pure data edit (append to `packs` + place it in `priority`).
- `app/presentation/bot/emoji_base.py`:
  - `resolve_emoji_id(glyph)` — walks `priority`, returns the first pack's document id, or `None` when uncovered.
    **VS16-tolerant**: tries the exact glyph, then its trailing-U+FE0F-toggled twin, so `⭐ ↔ ⭐️`, `⚠ ↔ ⚠️`,
    `🖼 ↔ 🖼️` all resolve to the same id regardless of which presentation form the base stored.
  - `base_glyphs()` — every pack key (+ each key's VS16 twin), deduped, sorted **longest-first**, cached. This is
    the source for the matcher's regex alternation.

## A. Text emoji → `<tg-emoji>`

`app/presentation/bot/markup.py` → `convert_emoji(text)` runs at the send boundary **before** `md_to_html`:

- **Matching** is a single regex **alternation of every base glyph, longest-first (greedy)**, compiled ONCE and
  cached (`_emoji_pattern`, keyed off the cached base). Longest-first is load-bearing for **multi-codepoint**
  correctness — a ZWJ family (`👨‍👩‍👧`), a VS16 pair (`⚠️`), a keycap (`1️⃣`) or a flag wins over its shorter
  sub-glyphs, so a cluster is matched and branded as ONE unit and **never split** (the corruption a naive per-char
  scan causes). Each glyph is `re.escape`'d (defence in depth for a future keycap like `*️⃣` / `#️⃣`).
- **Skin-tone guard**: no base glyph carries a Fitzpatrick modifier, so `👍🏽` could only ever match the bare `👍`
  and leave a dangling swatch. A trailing negative lookahead `(?![\U0001F3FB-\U0001F3FF])` declines such a match —
  the whole modified emoji stays **whole + plain** rather than split.
- **Output** is the existing `⟦emoji:<id>:<glyph>⟧` sentinel (`markup.custom_emoji`), which `md_to_html` rewrites
  to a balanced `<tg-emoji emoji-id="<id>">glyph</tg-emoji>`. Running the emoji step BEFORE `md_to_html` keeps
  everything flowing through the ONE balanced send path — **the HTML-balance invariant is preserved** (a broken tag
  crashes the send). The `<id>` is a digits-only value that `custom_emoji` validates.
- **No double-wrap**: `convert_emoji` splits the text on any already-present sentinel (`_SENTINEL_SPLIT`) and only
  converts the plain segments, so an author-side `custom_emoji` (e.g. `_flag_mark`'s ✅/❌) is never re-wrapped.
- **Graceful**: an uncovered glyph (`resolve_emoji_id` → `None`) stays plain; a missing/malformed base makes
  `_emoji_pattern` return `None` → the converter is a no-op. It never raises, so it can never break a send.

## B. Button emoji → `icon_custom_emoji_id`

Button labels are NOT run through `md_to_html` (they carry no entity markup), so a leading glyph stays plain unless
branded via the icon slot. At the send boundary, `_brand_markup(reply_markup)` rebuilds the keyboard immutably
(pydantic `model_copy`): for each `InlineKeyboardButton` / `KeyboardButton` whose `text` begins with a **covered**
emoji (`_leading_emoji_pattern`, anchored `^`, same longest-first alternation + skin-tone guard), it sets
`icon_custom_emoji_id=<id>` and strips the leading emoji (+ one following space) from `text` — so the user sees the
branded icon, not the plain glyph AND the icon. Uncovered / no leading emoji ⇒ the button is returned unchanged
(identity-preserving, so the boundary skips a redundant `reply_markup` update). Every other field (`callback_data`
/ `url` / `web_app` / `copy_text` / …) is preserved. `icon_custom_emoji_id` exists on both button types (aiogram
3.28, Bot API — requires the owner's Premium).

## Toggle (kill-switch)

`settings.bot_use_custom_emoji` (`BOT_USE_CUSTOM_EMOJI`, default **True**). When **False**, the boundary skips both
the text converter and the button-icon branding entirely → plain glyphs everywhere. This is the rollback lever for a
high-blast-radius change: `md_to_html` (legacy markdown → HTML) still runs; only the emoji branding is disabled.
`settings` is captured at import, so flipping the env var takes effect on the next **process restart** (config
change + restart — not a hot flip).

## Absent glyphs & the /getme swaps

`🗄`, `📋`, `🧾` are NOT in any current pack. Any still-absent glyph anywhere just stays plain (fine). But so that
the admin `/getme` panel is fully premium, its three uncovered glyphs were swapped to covered near-equivalents (in
the `.po` locale msgstrs — msgids unchanged, so `check_locales` stays 4/4):

| where (i18n key)                         | was | now | note |
|------------------------------------------|-----|-----|------|
| `getme.health.db_ok` / `db_error`        | 🗄  | 🗃  | Baza/health line |
| `getme.btn.copy_id`                       | 📋  | 📎  | Copy-id button icon |
| `getme.btn.set_commands`                  | 🧾  | 📝  | Set-commands button icon |

Each replacement resolves via `resolve_emoji_id`.

## Performance & safety

The converter runs on **every** message. The alternation regex is compiled exactly once (cached, keyed off the
cached base), so the per-message cost is O(len(text)) matching. A malformed base, a resolver miss, or an unusable
id all degrade to the plain glyph — no path raises, so branding can never crash a send.

## Tests

`tests/test_emoji_convert.py` — text converter (simple / VS16 / ZWJ-intact / skin-tone-whole / keycap / uncovered
/ toggle-off / no-double-wrap / balance-with-markup-and-blockquote) + button branding (leading emoji → icon +
stripped text, uncovered/no-emoji unchanged, CopyText/url/web_app keep their action, reply keyboard, markup rebuild
only when changed) + base/resolver invariants. `tests/test_tgbot_markup.py` pins the `md_to_html` sentinel path;
`tests/test_admincmd.py` pins the /getme panel (its `_flag_mark` sentinels + the three swapped glyphs).
