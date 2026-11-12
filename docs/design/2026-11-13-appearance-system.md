# Appearance system — user-selectable layout and skin (2026-11-13)

Owner decisions (taken with the product owner, 2026-11-13):

| Topic | Decision |
|---|---|
| What the viewer picks | **Two independent axes**: a **layout** (structure) and a **skin** (look). |
| Layouts | `classic` (today's parchment shell on `main`), `afisha` (concept A), `kod` (concept B), `arxiv` (concept C). |
| Skins | All twelve: `dashboard` (today's soft cards), `swiss`, `flat`, `material`, `editorial`, `neobrutalism`, `terminal`, `glass`, `neumorphism`, `clay`, `aurora`, `skeuomorphism`; plus `native` = "the layout's own palette" (the default). |
| Light / dark | Stays a separate switch (`tezkino.theme`, `data-theme` on `<html>`). Every skin ships both. |
| Where stored | Signed-in viewer (Telegram Mini App `initData`): on the server, mirrored to `localStorage`. Anonymous: `localStorage` only. Default for a new viewer: layout `classic`, skin `native`, mode from the OS. |
| Delivery | One PR. |

## 1. Contract

Two attributes on `<html>`: `data-layout="classic|afisha|kod|arxiv"`, `data-skin="native|dashboard|…"`. Existing `data-theme="light|dark"` stays.

Storage key `tezkino.appearance` = `{"layout":"classic","skin":"native"}` (JSON, validated; unknown values fall back to defaults).

Server: `GET /api/me/appearance` → `{layout, skin, stored}` (`stored` is `false` and the values are the defaults when the viewer never chose); `PUT /api/me/appearance` body `{layout, skin}` → same shape with `stored: true`. Auth is `require_viewer` (as the other `/api/me/*` routes). Values outside the allowed sets → 422. Table `viewer_appearance(telegram_id PK, layout, skin, updated_at)`.

### 1.1 Skin tokens (`--sk-*`)

A skin file sets only these custom properties, once for `[data-skin="x"][data-theme="light"]` and once for `[data-skin="x"][data-theme="dark"]`.

Colour: `--sk-bg` (page), `--sk-surface`, `--sk-surface-2`, `--sk-ink` (primary text), `--sk-text-2`, `--sk-text-3` (meta ≥12px only), `--sk-line`, `--sk-line-strong`, `--sk-accent`, `--sk-accent-ink` (text on accent), `--sk-accent-wash`, `--sk-live`, `--sk-scrim`.
Shape: `--sk-radius-sm`, `--sk-radius`, `--sk-radius-lg`, `--sk-border-w`, `--sk-shadow-1` (resting card), `--sk-shadow-2` (raised / hover), `--sk-shadow-inset`, `--sk-blur` (backdrop blur radius, `0px` when unused).
Surface paint: `--sk-card-bg` (any CSS `background`, solid colour or gradient), `--sk-backdrop` (page background image/gradient, `none` when unused).
Type: `--sk-font-display`, `--sk-font-body`, `--sk-font-mono`, `--sk-display-weight`, `--sk-display-tracking`, `--sk-label-case` (`none` or `uppercase`).

Rules:
- Contrast (WCAG AA, measured on the final computed colours): `--sk-ink` on `--sk-bg` and on `--sk-surface` ≥ 7:1; `--sk-text-2` ≥ 4.5:1; `--sk-text-3` ≥ 3:1; `--sk-accent-ink` on `--sk-accent` ≥ 4.5:1. Neumorphism and glass are the usual offenders: darken the text, never lighten the surface.
- No external requests: fonts are self-hosted via `@fontsource/*` (already the rule: CSP, offline Mini App). A skin may only reference fonts that are installed; add the `@fontsource` package when needed and import it from the skin's loader.
- `backdrop-filter` is allowed only behind `@supports (backdrop-filter: blur(1px))` and `@media (prefers-reduced-transparency: no-preference)`; always provide an opaque fallback `--sk-card-bg`.
- `@media (prefers-reduced-motion: reduce)` disables skin animations (aurora drift).

### 1.2 Layout adapter

A layout owns its CSS, but its token block must read skin tokens with the layout's own palette as the fallback, for example `--canvas: var(--sk-bg, #0c0d0f);` and `--radius: var(--sk-radius, 4px);`. `native` sets no `--sk-*`, so every layout looks exactly like its concept. Cards, buttons, inputs, chips, panels, the top bar and modals must take radius, border width, shadow, surface paint, fonts and label case from the tokens, otherwise the skin change is invisible.

Layout CSS is scoped: every selector is prefixed `html[data-layout="<id>"]` at build time (postcss prefix plugin, `:root`/`html`/`body` rewritten to that prefix) so two layouts never leak into each other after a switch. `@keyframes` names are prefixed with the layout id.

### 1.3 Files

```
platform/cinema/src/
  lib/appearance.ts            store (localStorage + server sync), types, validation
  lib/appearance.test.ts
  components/AppearancePicker.tsx   modal: 4 layouts × 13 skins, live preview, light/dark
  skins/registry.ts            ids, labels (uz/ru), preview swatches, loaders
  skins/<id>.css               one per skin (12)
  layouts/<id>/…               self-contained layout packages (classic, afisha, kod, arxiv)
  layouts/index.ts             lazy loaders: layout id → { default: AppRoutes }
  App.tsx                      picks the layout, mounts <AppearancePicker/>
platform/backend/app/routers/me.py     GET/PUT /api/me/appearance
platform/backend/alembic/versions/00NN_viewer_appearance.py
platform/backend/tests/test_appearance_api.py
scripts/appearance_matrix.cjs  Playwright matrix (layout x skin x mode x page)
scripts/skin_contrast.py       WCAG contrast gate for the 12 skin files
```

Every layout shows an **Appearance** button in its top bar and a link in its footer; both open the same picker. The route `/appearance` also opens it (deep link from the bot).

## 2. Acceptance

1. Picking a layout and a skin changes the page immediately, survives a reload, and is restored on another device for a signed-in viewer.
2. `native` + each layout is pixel-comparable to the concept branch it came from (same tokens; screenshots checked).
3. All 4 layouts × 13 skins × 2 modes render home, browse, search, title, favorites and the picker without console errors, overlap or unreadable text (matrix script screenshots, contrast gate green).
4. A layout's CSS never affects another layout (switch back and forth, no leftovers).
5. Cinema `type-check + build + test`, platform `ruff + pytest`, migrations job: all green. New validation has negative tests (bad layout/skin → 422; corrupt localStorage → defaults).
6. Initial JS for a viewer loads only the active layout and skin (code-split); the picker lazy-loads previews.
