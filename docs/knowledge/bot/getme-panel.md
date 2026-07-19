# `/getme` — interactive admin control panel

The admin `/getme` command (`app/tgbot/admincmd.py`) is a modern, interactive Telegram panel, not a static text
dump (PO UI/UX decision 2026-07-19: the old dump scored 55/100 UX, 10/100 modernity). It is gated on
`BOT_ADMIN_IDS` — **fail-closed** on both the command AND every callback (a stale keyboard on a demoted admin's
chat does nothing).

## What the panel shows

- **Human-readable capability lines** (the primary view): "Guruhlarga qo'shiladi", "Inline qidiruv yoqilgan", …
  — one i18n key per flag (`getme.cap.*`), rendered in the admin's UI locale. `has_main_web_app` is always ❌ and
  the admin **cannot** fix it from the panel (it is a BotFather global setting), so that ONE line gets a dim
  affordance hint (`getme.cap.web_app_hint` → " — BotFather'da sozlanadi") instead of being an unexplained dead-end.
- **Menu-button line**: shows a friendly localized label in the primary view (`getme.menu.type.web_app` →
  "Mini App", `.commands` → "Buyruqlar ro'yxati", `.default` → "yo'q"; an unknown token falls back to the raw
  token). The RAW Bot-API token still appears in the technical blockquote (`getme.raw.menu_button`) so nothing is
  lost, and the empty/non-web-app **warning logic stays on the REAL type** (`_menu_type`), not the label.
- **Actionable warnings**: empty command menu (`getme.warn.no_commands`), non-web-app menu button
  (`getme.warn.menu_not_webapp`).
- **Health block** (`getme.health.*`): webhook (set + pending / long-polling / unknown), Stars balance
  (`get_my_star_balance`, skipped gracefully if the bot has no Stars), DB (`SELECT 1` probe).
- **Collapsed technical view**: the RAW Bot-API flag names (`can_join_groups`, …) + the raw menu-button token
  inside a single `<blockquote expandable>` — available on tap, collapsed by default.
- **Inline keyboard**: 🔄 refresh (edits in place) · 📝 set commands · 🎬 set Mini-App menu · 📎 copy id (a
  `CopyTextButton`, Bot API 7.11, one-tap copy of the bot id — no handler needed). The set-commands glyph is 📝
  (not 📋) so it does not collide with the copy-id button. Glyphs were chosen to be COVERED by the branded emoji
  base (see [premium-emoji.md](premium-emoji.md)): the copy-id was 📋 and set-commands 🧾, but neither pack carries
  those, so they were swapped to 📎 / 📝 (which do resolve) so every /getme button icon renders premium. The DB
  health line was likewise 🗄 → 🗃. With the system-wide converter every emoji here becomes a `<tg-emoji>` (text)
  or an `icon_custom_emoji_id` (button icon) at the send boundary — the `_flag_mark` sentinel for ✅/❌ is now
  redundant but idempotent (the converter does not double-wrap an existing sentinel).
- **Message effect**: a subtle 🎉 (`message_effect_id=5104841245755180586`) on the INITIAL send only — Telegram
  does not allow effects on edits, so the refresh re-render has none. Private chat only.
- **Modernity touches (Bot API 7.0) on the initial send**: `link_preview_options=LinkPreviewOptions(is_disabled=
  True)` (no stray URL preview card) and a best-effort 👀 acknowledgement reaction on the admin's `/getme` command
  message (`set_message_reaction`, wrapped so a failure never breaks the command).

## Performance — parallel fan-out

`_gather` fetches all six live signals (`get_me` / `get_my_commands` scoped / `get_chat_menu_button` /
`get_webhook_info` / `get_my_star_balance` / DB probe) CONCURRENTLY via `asyncio.gather(..., return_exceptions=True)`
(was strictly serial ~600-1300ms). The **required trio** (`get_me` / commands / menu) re-raises on failure; the
**optional trio** (webhook / Stars / DB) each degrade to `None`/`False` and log, so one failing endpoint never
blanks the panel or fails the whole gather. `_apply_commands` likewise fans out its 4 per-locale `set_my_commands`
writes in parallel. `_gather` returns a typed `PanelData` `TypedDict` (the render layer's dict-key contract).

## Crash guard — a panel older than 48h

Telegram delivers `callback.message` as an `InaccessibleMessage` (no `edit_text`) or `None` once the panel is >48h
old. `_render_panel_edit` guards `isinstance(callback.message, Message)` FIRST (an `InaccessibleMessage` is NOT a
`Message` subclass) and toasts `getme.toast.stale` ("re-run /getme") instead of raising the `AttributeError` the old
`except TelegramBadRequest` did not catch. The edit-error handling also degrades "message to edit not found" and
"message can't be edited" to the same toast; "message is not modified" is a benign no-op; any other
`TelegramBadRequest` re-raises. Each successful `setcmds`/`setmenu` mutation emits an audit `logger.info` line
recording the acting admin's `telegram_id` + what changed (a forensic trail).

## The expandable-blockquote-through-`md_to_html` problem (and how it's solved)

The bot sends in HTML parse mode and every message routes through `md_to_html` (`app/tgbot/markup.py`), which
**HTML-escapes `<` `>` first**. A literal `<blockquote expandable>` in an author template would become
`&lt;blockquote…&gt;` and render as text.

Solution — a **line marker in the dialect**, not hand-written tags. An author line beginning with `>>> ` is a
blockquote line; a contiguous run collapses to ONE balanced `<blockquote expandable>…</blockquote>`. The wrapping
runs AFTER the `<`/`>` escape (it matches the *escaped* marker `&gt;&gt;&gt; `), so the emitted `<blockquote>`
tags are the only raw `<>` left — the **balance invariant** (one open, one close per run) is preserved. The
marker is author-only in practice: a user value whose escaped form is `&gt;&gt;&gt; ` at column 0 *would* open a
(still-balanced) blockquote, but every caller interpolates user content after a line prefix and `sanitize_filename`
strips newlines, so no user value reaches column 0. This keeps the whole panel on the single send path (no HTML
bypass), so interpolated user values are `md_escape`'d exactly as everywhere else.

Custom emoji uses the same idea: `custom_emoji(id, glyph)` emits a `⟦emoji:<id>:<glyph>⟧` sentinel that
`md_to_html` rewrites to `<tg-emoji emoji-id="<id>"><glyph></tg-emoji>` after the escape. The id must be
ASCII-digits-only (validated at the sentinel stage) so no unvalidated value ever reaches the tag attribute. And
`md_escape` entity-encodes the sentinel brackets `⟦`/`⟧`, so **no user value can forge a `<tg-emoji>`** (a file
named `⟦emoji:5:x⟧` renders the brackets literally instead of failing that user's send).

## Branded custom-emoji flags — the prioritized emoji base

The bot owner has Telegram Premium, so the bot renders ✅/❌ as branded animated `<tg-emoji>` custom emoji (Bot
API 9.4). Which document id to use for a glyph is resolved through a **prioritized base** (PO decision 2026-07-19):

- **`app/tgbot/emoji_base.json`** — `{ "priority": [...packs], "packs": { pack: { glyph: id } } }`. Shipped
  priority: **`TgAndroidIcons` → `tgmacicons` → `RestrictedEmoji`**, each seeded with verified ✅/❌ ids.
- **`app/tgbot/emoji_base.py`** — `resolve_emoji_id(glyph)` walks `priority` and returns the id from the FIRST
  pack that has the glyph, else `None`. lru-cached; a malformed base degrades to plain glyphs.
- `_flag_mark(ok)` (admincmd.py) resolves ✅/❌ through it and emits the `custom_emoji()` sentinel.

**To add a pack:** append it to `packs` (glyph→id) and place it in `priority` — pure data edit, no code. Get ids
live with `get_custom_emoji_stickers` (an extractor bot / the MTProto method), never hardcode unverified ids.

**Fallback is automatic and layered:** `BOT_USE_CUSTOM_EMOJI=false` forces plain glyphs; a glyph no pack carries →
plain; and the plain glyph inside `<tg-emoji>` is the mandatory char Telegram shows to non-premium viewers and
**when the owner's Premium lapses** (e.g. after 6 years) — so the branded look degrades to clean ✅/❌ with no
change. `custom_emoji()` also rejects any non-ASCII-digit id, so an invalid id can never reach the tag.

## The two action callbacks that fix real gaps

- **🧾 Set commands** (`getme:setcmds`) — registers the managed command set per-language via
  `set_my_commands(language_code=…)` for uz/ru/en/kk (from `ordered_locales()`), scoped to all private chats, in
  parallel (`asyncio.gather`). Command NAMES stay literal; DESCRIPTIONS are i18n'd (`cmd.*`). Fixes the "0 commands"
  gap. Emits an audit log line on success.
- **🎬 Set Mini-App menu** (`getme:setmenu`) — `set_chat_menu_button(MenuButtonWebApp(web_app=WebAppInfo(url=
  settings.web_base_url)))` when the URL is `https://`, else resets to `MenuButtonDefault()` and toasts that an
  https URL is required. Fixes the "menu button = commands" gap. Emits an audit log line on success.

Both re-render the panel in place (`edit_text`) and toast on success only (a stale-panel re-render toasts "re-run
/getme" instead — see the crash-guard section above).

## Self-report scope traps (live-E2E bugs — read/write MUST use the same scope)

The panel writes then reads back its own config to confirm the action. Two scope asymmetries made the write
succeed but the read report stale state:

**Bug 1 — commands scope.** `set_my_commands` writes to `BotCommandScopeAllPrivateChats` (per language), but a
plain `get_my_commands()` reads the **DEFAULT** scope, which stays empty — so the panel forever showed "0 ta" and
the empty-commands warning never cleared. Fix: `_read_effective_commands` reads
`get_my_commands(scope=BotCommandScopeAllPrivateChats(), language_code=<current locale>)` (the count is
language-independent), falling back to the default scope if empty. Read the count a **DM user actually sees**.

**Bug 2 — menu-button global default does NOT round-trip.** `setChatMenuButton(MenuButtonWebApp)` with **no
`chat_id`** (global default) is NOT reflected by `getChatMenuButton` with no `chat_id`: the API reports the
built-in `commands` fallback back (`MenuButtonDefault` = "no specific value set" → resolves to `commands`). Live
E2E: 2× setmenu + read → still `commands`. Fix: scope **BOTH** the set and the get to the acting admin's chat
(`chat_id=callback.from_user.id`). A per-chat button DOES round-trip, the read/write are symmetric, and the admin
sees the Mini App button appear **in their own chat** (verifiable). `_gather(bot, admin_id)` threads the admin id.

Display nit fixed alongside: `MenuButton.type` is a `MenuButtonType` **StrEnum**, so `str(enum)` prints
`MenuButtonType.WEB_APP`; `_menu_type()` takes `.value` → clean `web_app` (the StrEnum `== "web_app"` comparison
in the warning was already correct).
