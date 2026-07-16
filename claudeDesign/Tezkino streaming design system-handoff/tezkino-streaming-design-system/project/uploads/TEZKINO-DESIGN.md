# Tezkino Design System

> Status: **Draft skeleton** — visual decisions to be locked in [Claude Design](https://claude.com/product/design), then written here, then implemented in code.
> Reference: `claude-reference-DESIGN.md` (Anthropic / Claude visual language notes).
> Method: Anthropic `frontend-design` skill in `.cursor/skills/frontend-design/SKILL.md`.

## Product brief (locked)

| | |
|---|---|
| **Product** | Tezkino — O‘zbek tilida tarjima kinoteatr (SPA + library) |
| **Audience** | Tez film topish, poster bo‘yicha skan, darhol tomosha |
| **Surfaces** | Cinema browse / watch · Library web · (optional) TV |
| **Job to be done** | 3 soniyada: kategoriya → film → play |
| **Out of scope for v1 redesign** | New catalog crawl, stream infra, Penpot as source of truth |

## Decision log (fill after Claude Design)

| ID | Decision | Options | Choice | Owner | Date |
|---|---|---|---|---|---|
| D1 | Canvas | Light parchment · Warm dark · Dual | _TBD in Claude Design_ | | |
| D2 | Accent | Terracotta `#C96442` · Coral `#D97757` · Keep gold `#C9A227` | _TBD_ | | |
| D3 | Display type | Serif (Georgia/Newsreader) · Keep Syne | _TBD_ | | |
| D4 | Body type | Sans (system / Manrope / IBM Plex) | _TBD_ | | |
| D5 | Signature | Editorial hero · Serif titles · Terracotta play · Broadsheet rails | _TBD_ | | |
| D6 | Card chrome | Soft radius 8–12 · Hairline / 0 radius · Ring-only shadow | _TBD_ | | |
| D7 | Motion | Almost none · Staggered rails · Hover lift only | _TBD_ | | |

## Claude language — principles (always)

These are **how Claude thinks**, not necessarily a 1:1 copy of claude.ai colors on a cinema app.

1. **Warm neutrals only** — no cool blue-grays. Every gray has a yellow–brown undertone.
2. **Typography carries personality** — serif for authority / titles; sans for controls.
3. **Scarce accent** — one brand color, mostly on CTA / play / focus. Not on every chip.
4. **Depth via rings & surfaces**, not heavy drop shadows or purple gradients.
5. **Whitespace = confidence** — sections breathe; don’t pack like a torrent site.
6. **One signature** — spend boldness once; everything else stays quiet.
7. **Copy is UI** — short Uzbek labels, sentence case, clear empty/error states.

## Candidate token set (Claude reference)

Use until D1–D7 are locked. Replace freely after Claude Design export.

```css
:root {
  /* Light (claude.ai–like) */
  --canvas: #f5f4ed;          /* parchment */
  --surface: #faf9f5;         /* ivory */
  --sand: #e8e6dc;
  --ink: #141413;
  --text-2: #5e5d59;          /* olive gray */
  --text-3: #87867f;          /* stone */
  --border: #e8e6dc;
  --accent: #c96442;          /* terracotta */
  --accent-soft: #d97757;     /* coral */

  /* Dark cinema variant of same warmth */
  --canvas-dark: #141413;
  --surface-dark: #30302e;
  --text-on-dark: #b0aea5;

  --font-display: "Newsreader", "Georgia", serif; /* Anthropic Serif stand-in */
  --font-body: "Manrope", system-ui, sans-serif;  /* Anthropic Sans stand-in */
  --radius: 10px;
  --ring: 0 0 0 1px rgba(20, 20, 19, 0.12);
}
```

## Anti-patterns (do not ship)

From Anthropic frontend-design skill + our past UI:

- Inter / purple gradient / generic “AI SaaS” hero
- Cool Netflix clone with neon cyan + harsh #000
- Gold chrome everywhere + redundant brand wordmarks
- Sticky header + sticky search colliding with rail titles
- SEO titles on cards (`2026 Qozoq Filmi…`)
- More than one competing accent (gold + terracotta + cyan)

> Note: cream + serif + terracotta is itself becoming an **AI default cluster**. If Claude Design picks that for Tezkino, we must still differentiate via **cinema-native signature** (poster typography, editorial featured row, watch immersion) — not paste a chat UI onto a film site.

## Screens to prototype in Claude Design

Order matters — lock system on the first two.

1. **Home / browse** — featured thesis + category rails + search
2. **Watch** — player, meta overlay, related rail
3. **Empty / loading / error** — skeleton, no results, stream fail
4. **Library login + app** (if dual surface)

Export / handoff: HTML or annotated frames + this file updated (D1–D7 filled).

## Implementation gate

Code rewrite in `tezkinobot/src` starts only when:

- [ ] D1–D7 filled above
- [ ] Claude Design link or exported HTML attached under `docs/design/exports/`
- [ ] One sentence signature written under “Signature”
- [ ] Accessibility floor agreed (focus ring, reduced motion)

### Signature (one sentence)

> _TBD — example: “Film title set in warm serif over a full-bleed featured poster; everything else is quiet sand and terracotta play.”_

## References

- Product: https://claude.com/product/design
- News: https://www.anthropic.com/news/claude-design-anthropic-labs
- Frontend skill blog: https://claude.com/blog/improving-frontend-design-through-skills
- Local skill: `.cursor/skills/frontend-design/SKILL.md`
- Local Claude tokens ref: `docs/design/claude-reference-DESIGN.md`
