# `/getme` — interactive admin control panel

The admin `/getme` command (`app/tgbot/admincmd.py`) is a modern, interactive Telegram panel, not a static text
dump (PO UI/UX decision 2026-07-19: the old dump scored 55/100 UX, 10/100 modernity). It is gated on
`BOT_ADMIN_IDS` — **fail-closed** on both the command AND every callback (a stale keyboard on a demoted admin's
chat does nothing).

## What the panel shows

- **Human-readable capability lines** (the primary view): "Guruhlarga qo'shiladi", "Inline qidiruv yoqilgan", …
  — one i18n key per flag (`getme.cap.*`), rendered in the admin's UI locale.
- **Actionable warnings**: empty command menu (`getme.warn.no_commands`), non-web-app menu button
  (`getme.warn.menu_not_webapp`).
- **Health block** (`getme.health.*`): webhook (set + pending / long-polling / unknown), Stars balance
  (`get_my_star_balance`, skipped gracefully if the bot has no Stars), DB (`SELECT 1` probe).
- **Collapsed technical view**: the RAW Bot-API flag names (`can_join_groups`, …) inside a single
  `<blockquote expandable>` — available on tap, collapsed by default.
- **Inline keyboard**: 🔄 refresh (edits in place) · 📋 set commands · 🎬 set Mini-App menu · 📋 copy id (a
  `CopyTextButton`, Bot API 7.11, one-tap copy of the bot id — no handler needed).
- **Message effect**: a subtle 🎉 (`message_effect_id=5104841245755180586`) on the INITIAL send only — Telegram
  does not allow effects on edits, so the refresh re-render has none. Private chat only.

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

## Branded custom-emoji flags (optional)

The bot owner is Telegram Premium, so the bot **can** use custom emoji, but we don't ship branded document IDs.
To enable branded ✅/❌ flags:

1. Create/own a custom-emoji sticker pack with a ✅ and a ❌ emoji.
2. Get their **custom-emoji document IDs** (e.g. via `@userinfobot`-style tools or the API).
3. Set the config:
   ```
   BOT_BRAND_EMOJI_YES=<document-id-of-the-✅-custom-emoji>
   BOT_BRAND_EMOJI_NO=<document-id-of-the-❌-custom-emoji>
   ```

When **unset** (default) or non-numeric, the panel falls back to plain ✅/❌ — we never emit an invalid id. The
plain glyph inside `<tg-emoji>` is also the mandatory fallback Telegram shows to non-premium viewers.

## The two action callbacks that fix real gaps

- **📋 Set commands** (`getme:setcmds`) — registers the managed command set per-language via
  `set_my_commands(language_code=…)` for uz/ru/en/kk (from `ordered_locales()`), scoped to all private chats.
  Command NAMES stay literal; DESCRIPTIONS are i18n'd (`cmd.*`). Fixes the "0 commands" gap.
- **🎬 Set Mini-App menu** (`getme:setmenu`) — `set_chat_menu_button(MenuButtonWebApp(web_app=WebAppInfo(url=
  settings.web_base_url)))` when the URL is `https://`, else resets to `MenuButtonDefault()` and toasts that an
  https URL is required. Fixes the "menu button = commands" gap.

Both re-render the panel in place (`edit_text`) and toast. Refresh handles Telegram's "message is not modified"
error gracefully (benign — just stops the spinner).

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
