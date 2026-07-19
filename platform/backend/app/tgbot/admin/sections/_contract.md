# Admin console section contract (READ THIS before adding a section)

The `/getme` admin console is a **dashboard shell** (`app/tgbot/admin/panel.py`) plus **self-registering section
modules** (`app/tgbot/admin/sections/`). Phase 1 shipped the shell + the two reference sections (`overview`,
`config`). This doc is the precise, example-driven spec for adding a Phase-2 section. Copy `overview.py` (read-only)
or `config.py` (with actions) — they are the canonical examples.

**The golden rule: adding a section = ONE new file + ONE import line.** You add `sections/<id>.py` and one
`from . import <id>` line in `sections/__init__.py`. You NEVER edit a central section list, the dashboard, or the
shell. Two section builders never touch the same line → no merge conflict.

---

## 1. The `Section` dataclass (`sections/base.py`)

```python
@dataclass(frozen=True, slots=True)
class Section:
    id: str                 # stable callback token: getme:nav:<id> navigates here; getme:sec:<id>:<action> is
                            #   your action namespace. Lowercase [a-z_], unique across sections.
    icon: str               # a premium-emoji glyph for the nav button (branded at the send boundary — pick a
                            #   glyph the emoji base COVERS; see §7).
    title_key: str          # i18n key of the localized section title: getme.sec.<id>.title (convention).
    order: int              # ascending sort in the nav grid. Reserve blocks of 10 (overview=10, config=20, …).
    render: RenderFn        # async (ctx: PanelContext) -> str  — the sub-panel BODY (markup-dialect text).
    keyboard: KeyboardFn    # async (ctx) -> InlineKeyboardMarkup | None  — your action buttons (default: none).
```

`render` returns the sub-panel **body**; the shell prepends the section's `icon + **title**` header and appends the
⬅️ back button, so **do not** render your own title header or back/nav buttons.

## 2. `PanelContext` — everything a section needs (no re-fetching)

```python
@dataclass(frozen=True, slots=True)
class PanelContext:
    bot: Bot            # the live aiogram Bot (call it ONLY for section-specific data; shared probes are below)
    admin_id: int       # the acting admin's telegram id == their DM chat id (the scope for menu-button read/write)
    locale: str         # the acting admin's UI language (already the active i18n contextvar; t("k") just works)
    signals: PanelData  # the SHARED probes from the ONE _gather the shell already ran — DO NOT re-fetch these
```

`signals` (a `TypedDict`, `panel.PanelData`) keys — the shell ran these **once** via `asyncio.gather` and hands
the same result to every section:

| key         | type                    | meaning                                                            |
|-------------|-------------------------|--------------------------------------------------------------------|
| `me`        | `User` (get_me)         | bot identity — `me.id`, `me.username`, `me.first_name`, cap flags   |
| `commands`  | `list[BotCommand]`      | the commands a DM user actually sees (scoped read, bug-1 correct)   |
| `menu`      | `MenuButton`            | the menu button scoped to `admin_id` (bug-2 correct); `.type` StrEnum |
| `webhook`   | `WebhookInfo \| None`   | `None` = endpoint degraded (render "unknown")                       |
| `stars`     | `int \| None`           | Stars balance, `None` = unavailable                                 |
| `db_ok`     | `bool`                  | DB `SELECT 1` liveness                                              |

**If your section needs data NOT in `signals`** (e.g. Metrics wants request counts), fetch it in your `render` via
`ctx.bot` or a core query — but keep it cheap; `render` runs on every nav tap. Do NOT re-fetch a shared probe.

## 3. Self-registration (read-only section — `overview.py`)

```python
from .base import PanelContext, Section, register

async def render(ctx: PanelContext) -> str:
    return f"{t('some.line')}\n\n>>> {t('detail')}"   # markup-dialect body; see §6

SECTION = register(
    Section(id="diagnostics", icon="🩺", title_key="getme.sec.diagnostics.title", order=30, render=render)
)
```

Then add `from . import diagnostics` to `sections/__init__.py` (alphabetical). That's it — the nav button appears,
`getme:nav:diagnostics` renders it. `register` raises on a duplicate id (fail-fast in dev).

## 4. A section WITH actions (owns a Router — `config.py`)

Give the section a `keyboard` and its own aiogram `Router`, and **append the router to `SECTION_ROUTERS`** so the
dispatcher includes it (before the terminal fallback):

```python
from aiogram import F, Router
from aiogram.enums import ChatType
from .base import SECTION_ROUTERS, PanelContext, Section, register

_CB = "getme:sec:diagnostics:"          # your action namespace (getme:sec:<id>:<action>)
_CB_PING = f"{_CB}ping"

async def keyboard(ctx: PanelContext) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text=t("getme.btn.something"), callback_data=_CB_PING))
    return kb.as_markup()                # the shell adds the ⬅️ back row — you don't

SECTION = register(Section(id="diagnostics", icon="🩺", title_key="...", order=30,
                           render=render, keyboard=keyboard))

router = Router(name="admin.section.diagnostics")
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)   # SAME filter as the shell (DM-only)
SECTION_ROUTERS.append(router)

@router.callback_query(F.data == _CB_PING)
async def ping(callback: CallbackQuery) -> None:
    # deferred import breaks the panel<->sections import cycle (import at CALL time, not module top)
    from ..panel import SECTIONS, audit, is_bot_admin, render_section_edit
    if not is_bot_admin(callback.from_user.id):          # FAIL-CLOSED re-check — MANDATORY on EVERY callback
        await callback.answer(t("admin.denied"), show_alert=True)
        return
    bot = callback.bot
    assert bot is not None
    # ... do the section-specific work (e.g. a probe / a mutation) ...
    audit(callback.from_user.id, "ping", result="ok")    # audit EVERY mutation (see §5)
    if await render_section_edit(callback, SECTIONS["diagnostics"]):   # re-render in place, crash-guarded
        await callback.answer(t("getme.toast.something_done"))
```

### Rules for section callbacks (all MANDATORY)

- **Fail-closed re-check.** Every callback re-checks `is_bot_admin(callback.from_user.id)` FIRST and denies with
  `t("admin.denied")` (a stale keyboard on a demoted admin must do nothing).
- **Private-chat filter.** Set `router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)`.
- **Callback naming.** `getme:sec:<id>:<action>` — disjoint per section, so section routers never collide and never
  fall through to the fallback router.
- **Re-render via the shell helpers, never `edit_text` directly.** Use `render_section_edit(callback, section)`
  (re-render your own sub-panel) or `render_dashboard_edit(callback)` (bounce to the dashboard). They run the shared
  gather AND the crash-guard for you (a panel older than 48h → a "re-run /getme" toast, never a crash). Both return
  `False` when the panel was stale (already toasted) — gate your success toast on the `True` return.
- **Deferred panel import.** `from ..panel import ...` INSIDE the handler, not at module top, to avoid the
  `panel` ↔ `sections` import cycle.

## 5. Mutations: the shared audit + confirm helpers

- **`panel.audit(admin_id, action, **fields)`** — emit the forensic log line for a mutation. Uniform, greppable:
  `getme audit: admin=777 setmenu menu=web_app`. Call it on EVERY mutating action.
- **Shared mutation helpers already in `panel`:** `apply_commands(bot)` (set the managed command set per locale) and
  `apply_menu(bot, admin_id)` (set the Mini-App menu). The config section calls these — reuse a shared helper rather
  than duplicating the Bot-API write, and put new shared mutations in `panel.py`, not a section, if two sections
  would need them.
- **Confirm guard for a destructive/irreversible mutation:** Phase 1 has no destructive action, so there is no
  built-in two-step confirm yet. If your section adds one (e.g. "reset webhook", "wipe X"), add a confirm step as a
  second callback (`getme:sec:<id>:<action>:confirm`) that re-checks the admin gate before mutating, and put the
  reusable confirm primitive in `panel.py` so later sections share it — flag this to the shell owner rather than
  hand-rolling a divergent one.

## 6. The send boundary — markup dialect (author text, NEVER raw HTML)

Your `render` returns **markup-dialect text**, converted at the ONE send boundary (`_HtmlMarkupBot` → `md_to_html`).
Never write raw `<b>`/`<blockquote>`/`<tg-emoji>` tags — they'd be HTML-escaped to literal text.

- `**bold**` → `<b>`, `__italic__` → `<i>`, `` `code` `` → `<code>`.
- A line starting with `>>> ` (marker + one space) is a blockquote line; a contiguous run collapses to ONE
  `<blockquote expandable>` (the collapsed technical view — see `overview._raw_flags_blockquote`).
- **Emoji are branded automatically.** Any emoji glyph in your text becomes a premium `<tg-emoji>` at the send
  boundary (system-wide, if `BOT_USE_CUSTOM_EMOJI`). Just write the plain glyph (✅, 🩺, …).
- **Interpolated user/dynamic values MUST be `md_escape`'d at the call site** (`from ..markup import md_escape`):
  `f"**{md_escape(name)}**"`. Trusted literals (Bot-API field names, integer ids) don't need it. The `me.id` is a
  trusted int; `me.username`/`first_name` are escaped in the dashboard header for you (that's the shell's job) —
  escape anything YOUR section interpolates.

## 7. i18n key convention

- Section title: `getme.sec.<id>.title`. Body/label lines: `getme.sec.<id>.<name>`. Toasts: reuse `getme.toast.*`
  or add `getme.toast.<name>`. Buttons: `getme.btn.<name>`.
- Add every new key to **all four** locales (`uz`/`ru`/`en`/`kk`) in `app/tgbot/locales/<loc>/LC_MESSAGES/bot.po`
  (uz is the reference — a missing key elsewhere renders the slug placeholder, not uz). Keep
  `python3 scripts/check_locales.py` at **4/4** (no drift). uz UI copy: sentence-case, short.
- **Icon glyphs must be covered by the branded emoji base** or they render plain. Covered examples verified for the
  reserved Phase-2 sections below. Check with
  `resolve_emoji_id("<glyph>")` (`app/tgbot/emoji_base.py`) — a `None` means pick another glyph.

## 8. Reserved Phase-2 sections (define these ids/icons/titles/order — they slot in cleanly)

The shell already renders whatever is registered; these are the agreed slots so Phase-2 builders don't collide:

| id            | icon | title_key                       | order | scope (what it will hold)                        |
|---------------|------|---------------------------------|-------|--------------------------------------------------|
| `overview`    | 🗂   | `getme.sec.overview.title`      | 10    | **(shipped)** capabilities · health · raw flags  |
| `config`      | ⚙️   | `getme.sec.config.title`        | 20    | **(shipped)** set-commands · set-menu (Phase-2 grows) |
| `diagnostics` | 🩺   | `getme.sec.diagnostics.title`   | 30    | webhook detail, self-test probes, connectivity   |
| `metrics`     | 📊   | `getme.sec.metrics.title`       | 40    | request/update counts, latency, Stars flow        |
| `security`    | 🛡   | `getme.sec.security.title`      | 50    | admin list, gate state, token/session hygiene    |
| `fleet`       | 🛰   | `getme.sec.fleet.title`         | 60    | storage-channel / MTProto session / instance state |
| `ledger`      | 💳   | `getme.sec.ledger.title`        | 70    | payments/entitlement ledger, Stars balance detail |

All seven icon glyphs above are confirmed covered by the emoji base (render premium). `ledger` touches
payments/monetization — that is a **PO-gate** surface (`/product-council`): don't add revenue-affecting behavior
without PO sign-off; a read-only view of existing ledger state is fine, a new charge/refund/price affordance is not.

## 9. Testing your section

Mirror `tests/test_admincmd.py`: a `_FakeBot`/`_FakeCallback`, `monkeypatch.setattr(panel, "is_bot_admin", ...)`
(the shell gate all sections funnel through), navigate via `getme_navigate` with `data=f"{_CB_NAV_PREFIX}<id>"`, and
assert on `md_to_html(cb.message.edits[-1]["text"])` with the balance check. For actions, call your handler directly
with a `_FakeCallback(data=_CB_<ACTION>)` and assert the mutation + audit log + re-render + fail-closed deny.
