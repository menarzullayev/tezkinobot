# aiogram bot: parse mode + WebApp buttons

Two live-testing bugs (`@tezkinotopbot`) and how they're solved. Both are production-relevant.

## 1. Never use legacy `Markdown` parse mode with command names

Legacy Telegram `Markdown` treats a lone `_` as an italic marker. Our command names (`/logout_all`,
`/newfolder`, `/deletefolder`) contain `_`, so `/help` crashed with
`TelegramBadRequest: can't parse entities: Can't find end of the entity`. This is a hard failure, not a
render glitch — the message is never delivered.

**Fix (implemented):** the bot runs in **HTML** parse mode (`build_bot`, `app/presentation/bot/__init__.py`). Handlers
still author the tiny `**bold**` / `__italic__` / `` `code` `` dialect. Safety is a **two-part boundary — you
need BOTH halves:**

**(A) `md_escape` at every interpolation site** (`app/presentation/bot/markup.py::md_escape`). Apply it to every
user-controlled value (file/folder names, raw `/newfolder` args, JWT-bearing URLs in `/web` and the
`get_web_link` fallback — a base64url JWT contains `_`) *at the point it is placed into an author template*,
e.g. `f"renamed to **{md_escape(name)}**"`. It HTML-escapes `& < >` and HTML-entity-encodes the markers
`` ` `` `*` `_` (→ `&#96;` `&#42;` `&#95;`) so a user value can never form or close a pair with the author's
markers (or with itself). **This is the S1 fix:** escaping only at the send boundary is *not enough* — once a
user value is concatenated in, an author `**` and a user `*` are indistinguishable, so a name like
`` **`**`** `` would emit overlapping `<b><code></b></code>` and Telegram rejects the send. Entities (not
stripping) are used because a stray user marker could cross-pair with author markup *elsewhere in the same
message*; an entity is inert to the pair regexes yet renders as the original glyph, and is lossless (the DB
value is untouched — we escape at *display* only). Button `text=` labels are plain text (never markup-parsed)
so they are **not** escaped.

**(B) `md_to_html` at the single send boundary** (`_HtmlMarkupBot.__call__`). Escapes the author template's
own `& < >` — `&` only when it is *not* already an entity, so the `&#96;`/etc. from `md_escape` survive — then
converts the author's *paired* `**`/`__`/`` ` `` markers. A lone `_` (command names) never matches the paired
`__...__` regex, so it stays literal.

- `_HtmlMarkupBot(Bot)` overrides `Bot.__call__` — the single dispatch point every `message.answer` /
  `edit_text` / `callback.message.answer` funnels through. It rewrites `text`/`caption` on outgoing
  `SendMessage`/`EditMessageText`/etc. via `model_copy` (no mutation of the caller's method), and only when
  `parse_mode` is the `Default` sentinel or explicit `ParseMode.HTML`. Zero handler call sites edited.
- `sanitize_filename` (`bot_common.py`, upload path) is left as-is — it maps `* < >`→`_` but leaves
  `` ` `` / `__` intact. That is fine because **display** is the only place markup is parsed, and every display
  site now runs `md_escape`. This keeps the raw name faithful in the DB.
- Tests: `tests/test_tgbot_markup.py` — includes an adversarial matrix (hostile names `` **`**`** ``, `a__b__`,
  `<b>x</b>`, JWT URLs, …) asserting balanced output through the real templates.

**Why the subclass, not middleware:** outgoing-text rewrite is not reachable from aiogram middleware
(middleware sees incoming updates); `Bot.__call__` is the one place all outbound API methods pass through.

**If you add a new markup marker or a handler that sets a non-HTML `parse_mode`:** update `md_to_html` and
the `_wants_html_markup` gate together, and add a round-trip test. **When you interpolate any user-controlled
value into message text, wrap it in `md_escape` — never hand-escape at call sites, and never trust a name.**

## 2. WebApp buttons require HTTPS — degrade to a URL button in dev

Telegram rejects `WebAppInfo(url=...)` unless the URL is HTTPS:
`Bad Request: ... Web App URL 'http://localhost:5173/...' is invalid: Only HTTPS links are allowed`.
`WEB_BASE_URL` is `https://library.tezkino.bugvector.uz` in prod but `http://localhost:5173` in dev.

**Fix (implemented):** `app/presentation/bot/keyboards.py::web_entry_button` is the single shared builder (funnel's
`_web_app_button` and File Manager's `_web_button` both alias it). HTTPS → real Mini-App (`web_app`) button;
non-HTTPS → plain `InlineKeyboardButton(url=...)` that opens the same authenticated `/auth?token=…` link in
a browser. Prod behaviour is identical; dev no longer crashes on send.
