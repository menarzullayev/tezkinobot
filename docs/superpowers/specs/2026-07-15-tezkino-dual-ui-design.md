> ⚠️ **QISMAN ESKIRGAN (2026-07-16):** dizayn yo'nalishi o'zgargan — eski branding (Syne + gold `#C9A227`) o'rniga Claude-dizayn (Newsreader serif + terracotta `#c96442`) qabul qilindi (`docs/design/`). Metodologiya: `2026-07-16-tezkino-ai-engineering-setup-design.md` (FROZEN). Bu hujjatning **arxitektura/streaming/auth qismlari** hali amal qiladi; **branding/dizayn qismlari** eskirgan.

---

# Tezkino dual UI — design

**Status:** Approved via Penpot (Figma abandoned). Code track unlocked.  
**Design tool:** [Penpot local](http://localhost:9001) — see [`penpot/README.md`](../../../penpot/README.md).  
**Supersedes:** [`2026-07-15-tezkino-demo-design.md`](./2026-07-15-tezkino-demo-design.md) (demo/fake-catalog design).

## Penpot

| Field | Value |
|-------|--------|
| **Host** | http://localhost:9001 |
| **Stack** | Self-hosted Penpot 2.16 (`tezkinobot/penpot/`) |
| **MCP** | `enable-mcp` + Cursor `penpot` server |
| **Pages** | Tokens · Cinema · Library (create in Penpot after first login) |

Figma file `8lpmHAIYtIQBTo6jy8YBEh` is abandoned; do not wait on Figma approve.

## Locked decisions

- **Two parallel fronts**, one brand token system: Cinema SPA (`tezkinobot/src/`) + Library React (`platform/web/`).
- **Penpot approved** → design-to-code unlocked. Cinema brand-first polish may ship; library token skin follows the same tokens.
- **Full catalog immediately** (~9277 with streams): virtual infinite poster grid + search; not a featured-only slice.
- Shared tokens in code: `src/styles/tokens.css` (+ optional `--tezkino-*` mirror for library).
- Brand-first hero: **Tezkino** Syne gold wordmark dominates the first viewport. Featured film CTA is secondary. No purple / soft-AI aesthetic.
- Cards only where interaction requires them (poster grid, file grid). Sharp radius (`2px`), not pill-heavy.
- Cinema ↔ Library: header link to `VITE_LIBRARY_URL` or `https://library.tezkino.bugvector.uz`; library nav **Kinoteatr → tezkino.bugvector.uz**.

## Token table

| Token | CSS | Value | Use |
|-------|-----|-------|-----|
| `bg/0` | `--bg-0` | `#0A0A0B` | Page background |
| `bg/1` | `--bg-1` | `#141416` | Elevated surface |
| `text/primary` | `--text` | `#F5F0E8` | Primary text |
| `accent/gold` | `--gold` | `#C9A227` | Brand accent, CTAs |
| `accent/red` | `--red` | `#8B1E1E` | Secondary / alert |
| Display font | `--font-display` | **Syne** | Brand, titles, hero |
| Body font | `--font-body` | **Manrope** | UI, meta, forms |
| `space/1`–`6` | `--space-1`…`--space-6` | 8 / 16 / 24 / 32 / 48 / 72 px | Spacing scale |
| `radius/sm` | `--radius` | `2px` | Controls, cards |
| Poster | — | **2:3** (160×240 desktop) | Interactive grid card |

Muted text in CSS: `rgba(245, 240, 232, 0.68)`. Soft gold: `rgba(201, 162, 39, 0.18)`.

## Screens (target)

### Tokens

| Frame | Notes |
|-------|--------|
| Tokens — Tezkino | Color swatches, Syne/Manrope, spacing, poster card, locked decisions |
| `Poster / Card` | 160×240 art + title + meta |

### Cinema

| Frame | Size | Notes |
|-------|------|-------|
| Cinema / Home — Desktop | 1440×2000 | Full-bleed hero (Tezkino dominant), search, category chips, virtual poster grid |
| Cinema / Home — Mobile | 390×1100 | Brand-first mobile hero + search + 2-col grid |
| Cinema / Search — Empty | 1440×900 | Focused search + empty state |
| Cinema / Watch — Player | 1440×1100 | Player stage, meta, related poster row |

### Library

| Frame | Size | Notes |
|-------|------|-------|
| Library / Login — Telegram | 1440×900 | Phone + Telegram code, Kinoteatr link |
| Library / App — Folders + Files | 1440×900 | Sidebar folders, continue watching, file grid, **Kinoteatr → tezkino.bugvector.uz** |

## Code tracks (unlocked)

| Track | Scope | Status |
|-------|--------|--------|
| Cinema | Brand-first home/watch polish, virtual catalog intact, loading/error consistency | Unlocked — in progress / shipping |
| Library | Token skin + layout polish, Kinoteatr nav | Unlocked — follow cinema tokens |

Do not regress virtual grid / AsilMedia catalog index loading.

## Out of scope (this cycle)

- Mass Telegram ingest / R2
- Android TV UI
- Featured-only catalog slice
