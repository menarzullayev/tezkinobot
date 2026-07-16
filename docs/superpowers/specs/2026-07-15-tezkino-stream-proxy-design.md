> ⚠️ **QISMAN ESKIRGAN (2026-07-16):** dizayn yo'nalishi o'zgargan — eski branding (Syne + gold `#C9A227`) o'rniga Claude-dizayn (Newsreader serif + terracotta `#c96442`) qabul qilindi (`docs/design/`). Metodologiya: `2026-07-16-tezkino-ai-engineering-setup-design.md` (FROZEN). Bu hujjatning **arxitektura/streaming/auth qismlari** hali amal qiladi; **branding/dizayn qismlari** eskirgan.

---

# Tezkino Stream Proxy — Design

**Date:** 2026-07-15  
**Status:** Approved (architecture + API)  
**Storage channel:** Tezkino Storage (`chat_id`: `-1003925522438`)  
**Bot:** `@BugVectorBot` (admin, `can_post_messages`)

## Goal

Serve films stored in a private Telegram channel to the public Tezkino web player (`https://tezkino.bugvector.uz`) via a PC-hosted backend that supports HTTP Range seeking and short-lived signed URLs.

## Constraints

- Host: always-on PC (not VPS for MVP)
- Public hostname: `stream.bugvector.uz` via Cloudflare Tunnel → PC
- Auth: HMAC signed play URLs (TTL ~10–15 minutes)
- Protocol: progressive MP4 + Range only (no HLS in MVP)
- File size: Local Bot API (Docker) — cloud `getFile` 20 MB limit is insufficient
- CORS: `https://tezkino.bugvector.uz` (+ `http://localhost:5173` for dev)

## Architecture

```
Browser (tezkino.bugvector.uz)
  → POST /v1/ticket { id }
  ← { playUrl, expiresAt }
  → GET /v1/play/:id?exp=&sig=  (Range)
Cloudflare Tunnel (stream.bugvector.uz)
  → Node Range proxy (PC)
       → index (SQLite/JSON): id → file_id, size, mime, message_id
       → Local Telegram Bot API (Docker)
            → Tezkino Storage channel
```

## Components

### 1. Local Bot API (Docker)

- Image: official `telegram-bot-api` (local mode)
- Env: `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, bot token via `--local`
- Serves large files for the bot without the 20 MB cloud cap

### 2. Range proxy (Node)

- `POST /v1/ticket` — issue signed play URL
- `GET /v1/play/:id?exp=&sig=` — validate signature, stream bytes with `Accept-Ranges` / `206`
- `GET /health` — proxy + Local API reachability
- `POST /v1/admin/register` — register film metadata (`ADMIN_TOKEN`)

Signing: `sig = HMAC-SHA256(STREAM_SIGNING_SECRET, `${id}:${exp}`)`, hex. Reject expired or bad signature.

### 3. Index

Per title:

| Field | Purpose |
|-------|---------|
| `id` | Tezkino movie id (e.g. `kalaxari-tuzogi`) |
| `chatId` | `-1003925522438` |
| `messageId` | Channel message id |
| `fileId` / `fileUniqueId` | Bot API file refs |
| `size`, `mime`, `title` | Player / Range headers |

### 4. Cloudflare Tunnel

Named tunnel hostname `stream.bugvector.uz` → `http://127.0.0.1:<proxy_port>`.

### 5. Frontend

[`src/streamAdapter.js`](../../../src/streamAdapter.js): for Telegram-backed movies, call ticket then set `<video src=playUrl>`. Keep AsilMedia CDN path for titles not yet in storage.

## Ingest (MVP)

1. Upload / send one MP4 to Tezkino Storage as `@BugVectorBot` (or user forward that bot can see).
2. Capture `message_id` + `file_id` from the send result.
3. `POST /v1/admin/register` (or seed JSON) with Tezkino `id`.

Later: optional bot listener that auto-indexes new channel posts.

## Error handling

| Case | Response |
|------|----------|
| Unknown id | 404 |
| Bad/expired sig | 403 |
| Local API down | 502 + `/health` unhealthy |
| Missing Range support upstream | 500 with log; do not claim Range |

## Out of scope (MVP)

- HLS / adaptive bitrate
- R2/CDN cache layer
- Multi-quality Telegram packs
- TMA-only auth
- Full AsilMedia catalog upload

## Success criteria

1. One registered test film plays on `tezkino.bugvector.uz` with seeking.
2. Play URL without valid `sig` fails.
3. PC stack restartable via `docker compose` + proxy process + `cloudflared`.

## Ops checklist (PC)

- Docker + Node (present on this machine)
- `cloudflared` (present)
- Secrets in `.env` (not committed): bot token, API id/hash, signing secret, admin token
- Disable sleep while serving
