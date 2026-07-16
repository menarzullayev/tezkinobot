> ⚠️ **QISMAN ESKIRGAN (2026-07-16):** dizayn yo'nalishi o'zgargan — eski branding (Syne + gold `#C9A227`) o'rniga Claude-dizayn (Newsreader serif + terracotta `#c96442`) qabul qilindi (`docs/design/`). Metodologiya: `2026-07-16-tezkino-ai-engineering-setup-design.md` (FROZEN). Bu hujjatning **arxitektura/streaming/auth qismlari** hali amal qiladi; **branding/dizayn qismlari** eskirgan.

---

# Tezkino demo — design

## Goal

Vite + vanilla JS kinoteatr mock: katalog, qidiruv, player. Barcha data fake. Keyin `streamAdapter` orqali asilmedia ulanadi.

## Routes

- `#/` — hero + qidiruv + janr filter + grid
- `#/watch/:id` — player + meta + o‘xshash

## Visual

- Dark cinema: `#0A0A0B` / `#141416`, text `#F5F0E8`
- Accent gold `#C9A227`, secondary red `#8B1E1E`
- Fonts: Syne (brand/display), Manrope (body)
- Full-bleed hero; motions: Ken Burns, card lift, route fade

## Data

`public/movies.json` — 10 film (title, year, genres, synopsis, poster, demoStream, featured).

## Stream

`streamAdapter.getStreamUrl(movie)` → demo MP4; keyin asilmedia.
