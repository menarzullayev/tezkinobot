# Layout packages

Each `layouts/<id>/` is a self-contained layout (see `docs/design/2026-11-13-appearance-system.md` §1.2-1.3):

- `index.tsx` default-exports ONE component that renders the layout's whole route tree
  (`/`, `/search`, `/favorites`, `/continue`, `/title/:id`, `/code/:numericId`, `/live`, `/live/zortv`, 404).
- It imports its own stylesheet and fonts. Every stylesheet under `layouts/<id>/` is scoped at build time by
  `vite.layout-scope.ts` to `html[data-layout="<id>"]`, so layouts never leak into each other.
- Its token block reads skin tokens with the layout's native value as the fallback
  (`--canvas: var(--sk-bg, #0c0d0f)`), so with the `native` skin the layout looks exactly like its source.
  Per-tier radius aliases (`--r-xs/sm/md/lg/pill/round`) are intentionally unset without a skin; each rule uses
  `var(--r-md, <native px>)`.
- `components/`, `pages/`, `lib/` inside a layout are LAYOUT-LOCAL. Anything a concept changed in a shared
  module (`theme`, `tone`, `taxonomy`, `titleText`, ...) lives in `layouts/<id>/lib/`; the shared `src/lib/*` keeps
  the classic behaviour.
- Layout-independent logic stays in `src/lib` (api, favorites, resume, identity, gate, hls, analytics, telegram,
  quality, format, recommendations, browseParams, useServerSync) and is imported by every layout.

Accepted debt: components are duplicated per layout (PosterCard, Hero, Footer, ...). A bug fix in a shared
behaviour (e.g. the catalog card honesty rules) has to be applied in each layout that renders it.
