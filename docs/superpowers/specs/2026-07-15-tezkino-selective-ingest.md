> ⚠️ **QISMAN ESKIRGAN (2026-07-16):** dizayn yo'nalishi o'zgargan — eski branding (Syne + gold `#C9A227`) o'rniga Claude-dizayn (Newsreader serif + terracotta `#c96442`) qabul qilindi (`docs/design/`). Metodologiya: `2026-07-16-tezkino-ai-engineering-setup-design.md` (FROZEN). Bu hujjatning **arxitektura/streaming/auth qismlari** hali amal qiladi; **branding/dizayn qismlari** eskirgan.

---

# Selective Telegram ingest + AsilMedia catalog wiring

**Date:** 2026-07-15  
**Status:** Spec (Phase 6) — not mass migration  
**Parent:** [`2026-07-15-tezkino-full-platform-design.md`](./2026-07-15-tezkino-full-platform-design.md)

## Goal

Keep AsilMedia CDN playback as the default cinema path. Use Telegram Storage only for **selectively curated** titles (HMAC public index). Do **not** dump ~9k+ AsilMedia rows into the cinema SPA or Storage channel in one shot.

## Catalog sources (today)

| Asset | Role |
|-------|------|
| `data/asilmedia/catalog.json` (+ array/summary) | Crawler inventory (large) |
| Cinema SPA `public/movies.json` (or equivalent) | Curated list for UI |
| `platform` `public_titles` / `POST /v1/admin/register` | Telegram-backed play ids (`merlin-65`, …) |

## Dual play paths (locked)

1. **CDN** — AsilMedia URLs in SPA catalog → direct `<video>` / HLS (no HMAC).
2. **Telegram** — SPA marks `streamProvider: "tezkino"` (existing `streamAdapter.js`) → `POST /v1/ticket` → FastAPI MTProto.

Ingest never replaces CDN for wholesale catalog; it adds optional Telegram-backed entries.

## Selective ingest pipeline (design)

```text
pick title from AsilMedia catalog
  → download CDN media (operator/script)
  → bot/helper posts to Tezkino Storage (-1003925522438)
  → capture channel_message_id + size/mime/title
  → POST /v1/admin/register { id, messageId, fileId?, … }
  → optional: add SPA movies.json entry with telegram id
```

### Constraints

- One title (or small batch) per operator session until tooling is proven.
- `tezkino_id` stable slug (e.g. series-episode) — same id cinema SPA already uses.
- Helpers must be Storage admins when using multi-bot upload.
- Secrets stay in env (`ADMIN_TOKEN`, bot tokens); never commit.

### Out of scope for Phase 6 completion

- Full corpus Telegram mirror / R2 CDN scale.
- Auto-sync every AsilMedia crawl into SPA without human curation.
- Replacing HMAC with JWT for cinema.

## SPA / API wiring (minimal)

- Prefer a **loader/filter** that unions curated `movies.json` with optional `telegram` play metadata — not a dump of `catalog_array.json`.
- Optional tiny helper (future): script under `platform/scripts/` that reads one AsilMedia id + Storage message and calls `/v1/admin/register`.
- Library web / TV stay JWT-personal; they do not load AsilMedia catalog.

## Completion criteria (Phase 6 “done” for this cycle)

1. This spec exists and is linked from the full-platform design / plan stub.
2. Public index + admin register land in FastAPI (Phase 2/4) so ingest has an API target.
3. No mass write of 10k titles into cinema SPA without an explicit follow-up plan.
4. Documented operator steps for adding **one** Telegram-backed title alongside CDN catalog.
5. Optional low-risk: note or stub loader only — no bulk migrate.

## Follow-up (later plan)

Expand into a full TDD task plan: ingest CLI, progress UI, SPA batch merge rules, and rate limits before any large curated slate.
