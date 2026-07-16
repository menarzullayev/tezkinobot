# Tunnel cutover: stream.bugvector.uz → FastAPI

**Status:** Code ready on platform backend. Ops cutover is manual (secrets + cloudflared).

## Target

| Before | After |
|--------|--------|
| `stream.bugvector.uz` → Node `stream-proxy` `:8787` (Local Bot API full file) | `stream.bugvector.uz` → FastAPI platform backend `:8000` (MTProto Range) |
| Index in `stream-proxy/data/index.json` | `public_titles` table (+ seed `platform/backend/data/public_titles.json`) |

## Endpoints (cinema SPA contract unchanged)

- `GET /health` → `{ ok, status, telegram, signing, titles }`
- `POST /v1/ticket` `{ "id": "merlin-65" }` → `{ playUrl, expiresAt, id, title }`
- `GET /v1/play/:id?exp=&sig=` → Range body via `parallel_stream_generator`
- `POST /v1/admin/register` Bearer `ADMIN_TOKEN` → upsert public title

CORS includes `https://tezkino.bugvector.uz` and `http://localhost:5173` (plus library host).

## Cutover steps

1. Fill `platform/.env` with `STREAM_SIGNING_SECRET` (reuse stream-proxy secret so existing tickets/docs match), `ADMIN_TOKEN`, Telegram API + `@BugVectorBot`, channel `-1003925522438`, helpers, `AUTH_USERS`.
2. `cd platform && docker compose up -d --build`
3. Confirm `curl https://stream.bugvector.uz/health` is still Node until DNS/tunnel flips.
4. Point Cloudflare Tunnel / cloudflared ingress for `stream.bugvector.uz` from `localhost:8787` → `localhost:8000`.
5. Verify `POST /v1/ticket` + `#/watch/merlin-65` seek on cinema SPA.
6. Stop Node proxy + Local Bot API containers (`stream-proxy/`).

## Retire `stream-proxy/`

After e2e success:

- Do not run `stream-proxy` long-term.
- Keep folder briefly as rollback reference, then archive or delete.
- Local Bot API full-download path is obsolete; MTProto serves Range.

See also: `docs/superpowers/specs/2026-07-15-tezkino-full-platform-design.md`.
