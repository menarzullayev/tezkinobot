# `/getme` — the admin console (navigable, extensible dashboard)

The admin `/getme` command is a navigable, multi-section **console** (Phase 1 of a 24-feature build, 2026-07-19).
`/getme` renders a compact **dashboard**; a nav grid takes the admin into **sections** (sub-panels). It is gated on
`BOT_ADMIN_IDS` — **fail-closed** on the command AND every callback (a stale keyboard on a demoted admin does
nothing). The old flat panel (PO UI/UX decision 2026-07-19: the pre-console dump scored 55/100 UX) is preserved
inside the **overview** section — nothing was lost.

## Package layout (`app/presentation/bot/admin/`)

- **`admin/panel.py`** — the SHELL: the `/getme` command → the dashboard; the nav/refresh callback router; the ONE
  shared `_gather` (get_me/commands/menu/webhook/stars/db, run once via `asyncio.gather`, passed to every section);
  the crash-guard, `edit_text` error handling, audit-log helper, shared mutation helpers (`apply_commands`/
  `apply_menu`), the 🎉 effect + 👀 reaction on the initial send, `LinkPreviewOptions`, the `is_bot_admin` gate.
- **`admin/sections/base.py`** — the section-registry CONTRACT: `PanelContext` (bot / admin_id / locale / shared
  `signals`), the `Section` dataclass (`id`/`icon`/`title_key`/`order`/`render`/`keyboard`), the `SECTIONS` registry
  + `register()`, and `SECTION_ROUTERS` (each action-owning section appends its Router).
- **`admin/sections/<id>.py`** — one file per section, **self-registering at import**. Ships: `overview` (read-only,
  the old panel's detail) and `config` (owns a Router: the set-commands / set-menu actions). Adding a section = a
  new file + one import line in `sections/__init__.py` — no central-list edit, so section builders never conflict.
- **`admin/sections/_contract.md`** — the precise, example-driven spec a section-builder agent reads.
- **`admincmd.py`** — a thin backward-compat shim re-exporting `router` + `build_admin_routers` from the package.

`build_dispatcher` wires the console via `build_admin_routers()` (the shell router + every section router), included
BEFORE the terminal fallback router so a `getme:sec:<id>:*` callback is matched by its own section router.

## The dashboard (entry screen)

- Header: `getme.dash.title` + identity (`@username · id(CopyText) · name`; the bare `@` is omitted when the
  username is empty).
- A rolled-up **health verdict** (`getme.dash.health_ok`/`_warn`/`_error`): ❌ when the DB probe fails (the one hard
  dependency), else ⚠️ with a warning count, else ✅ healthy. Detail lives in sections.
- The **actionable warnings** (empty commands / non-web-app menu) shown here so nothing regresses.
- A **nav keyboard** built dynamically from `SECTIONS` (`icon + localized title` → `getme:nav:<id>`, 2-column grid,
  by `Section.order`) + a 🔄 refresh + 📎 copy-id row. `getme:nav:<id>` edits in place to that section (its
  `render` + `keyboard` + a ⬅️ back button → `getme:nav:home`); `getme:nav:home` returns to the dashboard.

## The overview section (the old panel's detail, preserved)

- **Human-readable capability lines**: "Guruhlarga qo'shiladi", … — one i18n key per flag (`getme.cap.*`).
  `has_main_web_app` is always ❌ and unfixable from the panel (a BotFather global), so that ONE line gets a dim
  hint (`getme.cap.web_app_hint`).
- **Menu-button line**: a friendly localized label (`getme.menu.type.*`; unknown token falls back to the raw token).
  The RAW token stays in the technical blockquote (`getme.raw.menu_button`); the warning logic stays on the REAL
  type (`_menu_type`), not the label.
- **Health block** (`getme.health.*`): webhook (set+pending / long-polling / unknown), Stars balance (skipped
  gracefully if none), DB (`SELECT 1`).
- **Collapsed technical view**: the RAW Bot-API flag names + the raw menu-button token inside ONE
  `<blockquote expandable>`.

## The config section (the two mutation actions)

- Owns `router` (`admin.section.config`) with `getme:sec:config:setcmds` + `getme:sec:config:setmenu`. Each callback
  re-checks `is_bot_admin` (fail-closed), calls the shared `panel.apply_commands`/`apply_menu`, emits `panel.audit`,
  and re-renders the section in place via `panel.render_section_edit`. This is the reference for a section WITH
  actions (naming convention, deferred `..panel` import to break the cycle, crash-guarded re-render).

## Icons + emoji + modernity touches

- Section/button glyphs are chosen COVERED by the branded emoji base (see [premium-emoji.md](premium-emoji.md)) so
  they render premium: overview 🗂, config ⚙️, back ⬅️, refresh 🔄, copy 📎. (📋/🧾 are NOT covered — avoid.) The
  reserved Phase-2 icons 🩺/📊/🛡/🛰/💳 are all covered. With the system-wide converter every emoji becomes a
  `<tg-emoji>` (text) or `icon_custom_emoji_id` (button icon) at the send boundary; `_flag_mark`'s ✅/❌ sentinel is
  redundant-but-idempotent (the converter never double-wraps an existing sentinel).
- **Message effect**: a subtle 🎉 (`message_effect_id=5104841245755180586`) on the INITIAL send only — Telegram
  does not allow effects on edits, so nav/refresh re-renders have none. Private chat only.
- **Modernity touches (Bot API 7.0) on the initial send**: `link_preview_options=LinkPreviewOptions(is_disabled=
  True)` (no stray URL preview card) and a best-effort 👀 acknowledgement reaction on the admin's `/getme` command
  message (`set_message_reaction`, wrapped so a failure never breaks the command).

## Performance — parallel fan-out

`panel._gather` fetches all six live signals (`get_me` / `get_my_commands` scoped / `get_chat_menu_button` /
`get_webhook_info` / `get_my_star_balance` / DB probe) CONCURRENTLY via `asyncio.gather(..., return_exceptions=True)`
(was strictly serial ~600-1300ms). It runs ONCE per interaction (command or nav callback) and the result is passed
to every section as `PanelContext.signals` — sections never re-fetch a shared probe. The **required trio**
(`get_me` / commands / menu) re-raises on failure; the **optional trio** (webhook / Stars / DB) each degrade to
`None`/`False` and log, so one failing endpoint never blanks the panel or fails the whole gather.
`panel.apply_commands` likewise fans out its 4 per-locale `set_my_commands` writes in parallel. `_gather` returns a
typed `PanelData` `TypedDict` (the section dict-key contract).

## Crash guard — a panel older than 48h

Telegram delivers `callback.message` as an `InaccessibleMessage` (no `edit_text`) or `None` once the panel is >48h
old. `panel._edit_in_place` (the ONE place nav + section callbacks funnel through) guards
`isinstance(callback.message, Message)` FIRST (an `InaccessibleMessage` is NOT a `Message` subclass) and toasts
`getme.toast.stale` ("re-run /getme") instead of raising the `AttributeError` the old `except TelegramBadRequest`
did not catch. The edit-error handling also degrades "message to edit not found" and "message can't be edited" to
the same toast; "message is not modified" is a benign no-op; any other `TelegramBadRequest` re-raises. Every
mutation calls `panel.audit(admin_id, action, **fields)` → a uniform `getme audit: admin=<id> <action> …`
`logger.info` line (a forensic trail).

## The expandable-blockquote-through-`md_to_html` problem (and how it's solved)

The bot sends in HTML parse mode and every message routes through `md_to_html` (`app/presentation/bot/markup.py`), which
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

- **`app/presentation/bot/emoji_base.json`** — `{ "priority": [...packs], "packs": { pack: { glyph: id } } }`. Shipped
  priority: **`TgAndroidIcons` → `tgmacicons` → `RestrictedEmoji`**, each seeded with verified ✅/❌ ids.
- **`app/presentation/bot/emoji_base.py`** — `resolve_emoji_id(glyph)` walks `priority` and returns the id from the FIRST
  pack that has the glyph, else `None`. lru-cached; a malformed base degrades to plain glyphs.
- `_flag_mark(ok)` (in the overview section) resolves ✅/❌ through it and emits the `custom_emoji()` sentinel.

**To add a pack:** append it to `packs` (glyph→id) and place it in `priority` — pure data edit, no code. Get ids
live with `get_custom_emoji_stickers` (an extractor bot / the MTProto method), never hardcode unverified ids.

**Fallback is automatic and layered:** `BOT_USE_CUSTOM_EMOJI=false` forces plain glyphs; a glyph no pack carries →
plain; and the plain glyph inside `<tg-emoji>` is the mandatory char Telegram shows to non-premium viewers and
**when the owner's Premium lapses** (e.g. after 6 years) — so the branded look degrades to clean ✅/❌ with no
change. `custom_emoji()` also rejects any non-ASCII-digit id, so an invalid id can never reach the tag.

## The two action callbacks that fix real gaps (in the config section)

- **📝 Set commands** (`getme:sec:config:setcmds`) — `panel.apply_commands` registers the managed command set
  per-language via `set_my_commands(language_code=…)` for uz/ru/en/kk (from `ordered_locales()`), scoped to all
  private chats, in parallel (`asyncio.gather`). Command NAMES stay literal; DESCRIPTIONS are i18n'd (`cmd.*`). Fixes
  the "0 commands" gap. Emits `panel.audit(…, "setcmds", …)` on success.
- **🎬 Set Mini-App menu** (`getme:sec:config:setmenu`) — `panel.apply_menu` calls `set_chat_menu_button(
  MenuButtonWebApp(web_app=WebAppInfo(url=settings.web_base_url)))` when the URL is `https://`, else resets to
  `MenuButtonDefault()` and toasts that an https URL is required. Fixes the "menu button = commands" gap. Emits
  `panel.audit(…, "setmenu", …)` on success.

Both re-render the config section in place (`panel.render_section_edit`) and toast on success only (a stale-panel
re-render toasts "re-run /getme" instead — see the crash-guard section above).

## Self-report scope traps (live-E2E bugs — read/write MUST use the same scope)

The panel writes then reads back its own config to confirm the action. Two scope asymmetries made the write
succeed but the read report stale state:

**Bug 1 — commands scope.** `set_my_commands` writes to `BotCommandScopeAllPrivateChats` (per language), but a
plain `get_my_commands()` reads the **DEFAULT** scope, which stays empty — so the panel forever showed "0 ta" and
the empty-commands warning never cleared. Fix: `panel._read_effective_commands` reads
`get_my_commands(scope=BotCommandScopeAllPrivateChats(), language_code=<current locale>)` (the count is
language-independent), falling back to the default scope if empty. Read the count a **DM user actually sees**.

**Bug 2 — menu-button global default does NOT round-trip.** `setChatMenuButton(MenuButtonWebApp)` with **no
`chat_id`** (global default) is NOT reflected by `getChatMenuButton` with no `chat_id`: the API reports the
built-in `commands` fallback back (`MenuButtonDefault` = "no specific value set" → resolves to `commands`). Live
E2E: 2× setmenu + read → still `commands`. Fix: scope **BOTH** the set and the get to the acting admin's chat
(`chat_id=callback.from_user.id`). A per-chat button DOES round-trip, the read/write are symmetric, and the admin
sees the Mini App button appear **in their own chat** (verifiable). `panel._gather(bot, admin_id)` threads the
admin id (via `PanelContext.admin_id` to the sections).

Display nit fixed alongside: `MenuButton.type` is a `MenuButtonType` **StrEnum**, so `str(enum)` prints
`MenuButtonType.WEB_APP`; `_menu_type()` takes `.value` → clean `web_app` (the StrEnum `== "web_app"` comparison
in the warning was already correct). `_menu_type`/`_menu_label` now live in the overview section.

## Adding a section (Phase 2)

The full spec is [`app/presentation/bot/admin/sections/_contract.md`](../../../platform/backend/app/presentation/bot/admin/sections/_contract.md)
— the example-driven doc a section-builder agent reads. In short: add `admin/sections/<id>.py` with a module-level
`register(Section(id=…, icon=…, title_key="getme.sec.<id>.title", order=…, render=…, keyboard=…))`, add one
`from . import <id>` line to `sections/__init__.py`, and (if it has actions) a `Router` appended to
`SECTION_ROUTERS` whose callbacks use `getme:sec:<id>:<action>`, re-check `is_bot_admin` fail-closed, and re-render
via `panel.render_section_edit`. Reserved Phase-2 slots (ids/icons/order) are in the contract's §8 table:
`diagnostics`/`metrics`/`security`/`fleet`/`ledger` (`ledger` is a PO-gate surface — read-only unless PO-approved).
