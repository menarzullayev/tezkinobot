# Tezkino stream proxy (PC) — **RETIRED path**

> **Cutover:** Public HMAC play moves to FastAPI in `platform/` (`stream.bugvector.uz` → `:8000`).  
> See [`platform/docs/STREAM_CUTOVER.md`](../platform/docs/STREAM_CUTOVER.md).  
> Keep this folder only as rollback until FastAPI `merlin-65` e2e is confirmed, then stop Local Bot API + this Node server.

## Legacy run (rollback only)

```bash
cd stream-proxy
cp .env.example .env   # if needed — real secrets stay in .env (gitignored)
docker compose --env-file .env up -d
node src/server.js
```

Historical: system `cloudflared` routed `stream.bugvector.uz` → `localhost:8787`.

## Endpoints (contract preserved on FastAPI)

- `GET /health`
- `POST /v1/ticket` `{ "id": "merlin-65" }`
- `GET /v1/play/:id?exp=&sig=` (Range)
- `POST /v1/admin/register` (Bearer `ADMIN_TOKEN`)

## Notes (why retired)

- `TELEGRAM_LOCAL=1` + full `getFile` download was slow for large MP4s.
- FastAPI uses MTProto `parallel_stream_generator` for Range without Local Bot API full-download.
