> ⚠️ **QISMAN ESKIRGAN (2026-07-16):** dizayn yo'nalishi o'zgargan — eski branding (Syne + gold `#C9A227`) o'rniga Claude-dizayn (Newsreader serif + terracotta `#c96442`) qabul qilindi (`docs/design/`). Metodologiya: `2026-07-16-tezkino-ai-engineering-setup-design.md` (FROZEN). Bu hujjatning **arxitektura/streaming/auth qismlari** hali amal qiladi; **branding/dizayn qismlari** eskirgan.

---

# Tezkino Full Platform — Design

**Date:** 2026-07-15  
**Status:** Approved  
**Source plan:** `.cursor/plans/tezkino_full_platform_6f2e0174.plan.md` (do not treat as durable; this spec is the source of truth going forward)  
**Storage channel:** Tezkino Storage (`chat_id`: `-1003925522438`)  
**Bot:** `@BugVectorBot` (admin, helpers optional)

## Goal

Absorb TelePlay (backend, library web, Android TV, auth, folders) under the Tezkino brand in a monorepo layout, while keeping the open cinema SPA and AsilMedia CDN path intact. Replace the Node Local Bot API stream proxy with FastAPI + MTProto (PyroTGFork) for public HMAC playback; keep JWT streams for the personal library and TV surfaces.

## Locked decisions

| Decision | Choice |
|----------|--------|
| Scope | TelePlay backend / library web / TV / auth / folders under Tezkino branding |
| Surfaces | Dual: public cinema SPA (unchanged ticket contract) + authenticated “Mening kutubxonam” / admin web + TV library |
| Cinema auth | Login-free HMAC tickets (`id:exp`, TTL ~15m) — same contract as current `src/streamAdapter.js` |
| Library / TV auth | JWT Bearer + personal files / progress (TelePlay model) |
| Hosting (default) | PC Docker Compose + Cloudflare Tunnel (`stream.bugvector.uz` → FastAPI; library hostname separate or path). Cinema on Cloudflare Pages `tezkino.bugvector.uz` |
| AsilMedia | CDN playback path preserved; Telegram ingest only for curated titles |
| Branding | Syne + Manrope, gold `#C9A227`, dark tokens; bot copy “Tezkino”; Android `applicationId` → `uz.bugvector.tezkino` (new install) |
| Multi-bot | `TELEGRAM_HELPER_BOT_TOKENS` in Compose; helpers are Storage channel admins |
| Storage | Channel `-1003925522438` — do not change |

## Dual-surface architecture

```mermaid
flowchart LR
  subgraph public [Public]
    CinemaSPA["tezkino.bugvector.uz cinema SPA"]
    AsilCDN["AsilMedia CDN"]
  end
  subgraph tunnel [CF Tunnel PC]
    FastAPI["platform backend FastAPI"]
    PG[(Postgres)]
    MTProto["PyroTGFork pool"]
  end
  subgraph private [Authed]
    LibWeb["library.tezkino.bugvector.uz"]
    TV["Android TV Tezkino"]
    Bot["BugVectorBot"]
  end
  Channel["Tezkino Storage channel"]

  CinemaSPA -->|"POST /v1/ticket"| FastAPI
  CinemaSPA -->|"GET /v1/play HMAC"| FastAPI
  CinemaSPA --> AsilCDN
  LibWeb -->|"JWT /api/*"| FastAPI
  TV -->|"JWT /api/*"| FastAPI
  Bot --> FastAPI
  FastAPI --> PG
  FastAPI --> MTProto
  MTProto --> Channel
```

### Surfaces

| Surface | Audience | Hosting | Auth |
|---------|----------|---------|------|
| Cinema SPA | Public watch / catalog | Cloudflare Pages `tezkino.bugvector.uz` | None for browse; HMAC for Telegram-backed play |
| Library web | Personal library + admin | `library.tezkino.bugvector.uz` (or path under tezkino via reverse-proxy) | JWT |
| Android TV / mobile | Personal library playback | App → library API | JWT |
| Bot | Auth codes, deep links, ingest helpers | Telegram | Telegram login + `AUTH_USERS` / helpers |

Cinema SPA stays at repo root (existing Vite SPA). Library React app lives under `platform/web/`. Android under `platform/android/`. Backend under `platform/backend/`.

## Public HMAC vs JWT streams

| Surface | Auth | Endpoints |
|---------|------|-----------|
| Cinema | HMAC `id:exp` (TTL ~15m) | `POST /v1/ticket`, `GET /v1/play/:id?exp&sig` — MTProto Range inside play handler |
| Library / TV | JWT Bearer | Existing `/api/stream/{file_id}`, folders, progress |

**Signing (public):** `sig = HMAC-SHA256(STREAM_SIGNING_SECRET, `${id}:${exp}`)`, hex. Reject expired or bad signature. CORS: `https://tezkino.bugvector.uz` + `http://localhost:5173`.

**Public index:** map `tezkino_id` (e.g. `merlin-65`) → storage `channel_message_id` / Telegram file refs; either `is_public` on titles or a dedicated `public_titles` table. Cinema tickets resolve only from the public map.

**Private stream:** JWT stream only for files owned by `File.user_id` (TelePlay ownership model). No crossover: public HMAC must not expose private library files; JWT must not grant cinema public ids without ownership rules as designed for library.

**Play path (post-cutover):** FastAPI HMAC verify → public index → TelePlay-style `parallel_stream_generator` / MTProto (not Local Bot API full download).

Also expose `GET /health` compatible with tunnel / ops checks. Admin register equivalent of old `POST /v1/admin/register` (CLI or protected admin endpoint) maps `tezkino_id` ↔ channel message.

## Repo layout

```
tezkinobot/
  src/ …                    # cinema SPA (ticket contract preserved)
  public/ …                 # movies.json, assets
  stream-proxy/             # retired after Phase 2 cutover
  platform/                 # TelePlay import, Tezkino-branded
    backend/                # FastAPI, MTProto, Postgres
    web/                    # library Vite/React
    android/                # TV / mobile
    docker-compose.yml      # tezkino_* DB/network names
  docs/superpowers/
    specs/ …                # this design
    plans/ …                # phased implementation stub
```

- TelePlay contents → `tezkinobot/platform/` (`backend/`, `web/` library, `android/`, Compose). Git history optional.
- Cinema SPA remains at repo root.
- After tunnel cutover to FastAPI `:8000`, retire `stream-proxy/` (Node + Local Bot API full-download path ends).

## What to preserve

| Asset | Constraint |
|-------|------------|
| AsilMedia CDN path | Cinema continues to play CDN titles; no forced Telegram migration of the full catalog |
| Cinema SPA ticket contract | `streamAdapter.js` — `POST /v1/ticket` → `playUrl` → `<video>`; minimal SPA churn; `VITE_STREAM_API` same host post-cutover |
| Branding | Syne + Manrope, gold `#C9A227`, dark tokens on library + Android skins; bot strings “Tezkino” |
| Storage channel | `-1003925522438` — env and index config must keep this id |
| `@BugVectorBot` | Primary bot; API_ID / HASH / session volumes via Compose |

## Phased delivery

### Phase 1 — Import + rebrand + local Compose

- Import TelePlay → `platform/`.
- Rebrand strings / logo / API title / docs to Tezkino; Compose names `tezkino_*`.
- Wire env: channel `-1003925522438`, `@BugVectorBot`, API_ID/HASH, Postgres volume, session volume.
- Smoke: bot `/start`, login code, library web upload → JWT stream.

### Phase 2 — Public ticket on FastAPI + cutover

- Add FastAPI `/v1/ticket`, `/v1/play`, `/health` matching stream-proxy contract (CORS: tezkino + localhost).
- Play: HMAC verify → public index → MTProto Range streaming.
- Point tunnel `stream.bugvector.uz` → FastAPI `:8000` (replace Node `:8787`).
- E2E `merlin-65` (or equivalent); then stop Node proxy / Local Bot API.

### Phase 3 — Dual web surfaces

- Library Vite/React: hostname `library.tezkino.bugvector.uz` (or path reverse-proxy); Tezkino skin; nav link “Kinoteatr”.
- Cinema SPA: contract unchanged; shared CORS / `WEB_BASE_URL` for bot deep links.

### Phase 4 — Bot + admin whitelist

- Bot copy Tezkino; `AUTH_USERS`; optional helper bot pool (`TELEGRAM_HELPER_BOT_TOKENS`).
- Admin public title register (`tezkino_id` ↔ channel message) — CLI or protected admin API.

### Phase 5 — Android TV / mobile

- Package / strings / theme Tezkino; server URL → library API (JWT).
- ExoPlayer keeps existing `/api/stream` logic.

### Phase 6 — Catalog + ingest (later)

- Wire AsilMedia `data/asilmedia/` → SPA `movies.json` / API catalog (CDN play).
- Selective Telegram ingest (CDN download → bot post → public index) — separate detailed spec; not mass ~9k first.

## Out of scope (this cycle)

- Migrating the entire AsilMedia corpus to Telegram / R2 CDN scale.
- Running Node stream-proxy in parallel long-term (cutover window only).
- Rewriting TelePlay in Node.

## Success criteria

1. Open `#/watch/merlin-65` (or equivalent) without login; seek works; bytes via MTProto.
2. Library web: login, folders, upload, watch progress, JWT stream.
3. TV app connects to the same API under Tezkino branding.
4. AsilMedia CDN titles keep working in the cinema SPA.
5. This design doc (and the companion plan stub) exist under `tezkinobot/docs/superpowers/`.

## Related docs

- Stream proxy (superseded for public play after Phase 2): `docs/superpowers/specs/2026-07-15-tezkino-stream-proxy-design.md`
- Tunnel cutover: `platform/docs/STREAM_CUTOVER.md`
- Selective ingest / AsilMedia (Phase 6): `docs/superpowers/specs/2026-07-15-tezkino-selective-ingest.md`
- Implementation phases stub: `docs/superpowers/plans/2026-07-15-tezkino-full-platform.md`
