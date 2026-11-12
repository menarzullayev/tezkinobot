# ADR-027: Telegram storage migration POC

**Status:** Accepted (POC)  
**Date:** 2026-08-25  
**Depends on:** ADR-024 (reel codes), ADR-013 (hybrid ingest), ADR-011 (entitlement gate)

## Context

AsilMedia catalog (~10k titles) is served via `source_type=proxy` today. The migration POC uploads films to Tezkino Storage and serves them via Telegram MTProto (`copy_message` in bot, Range stream in cinema).

POC film: `as-18427` / numeric `18427` / catalog id `10761` / direct code `59381`.

### Bridge slug prefix (2026-08)

Ingest bridge ids renamed **`am-{id}` → `as-{id}`** (AsilMedia / _asil_). The old prefix reads as vulgar in Uzbek. Canonical helper: `core/constants/bridge_id.py`. DB migration: `scripts/migrate_bridge_id_prefix.py`. Legacy `am-*` is still parsed for read-compat only.

## Decisions

### 1. `POST /v1/admin/register` flips proxy → telegram

When `messageId` is provided:

- Set `source_type=telegram`
- Clear `stream_url` and `stream_variants` (proxy crawl URLs must not remain)
- Persist optional `telegramVariants` map: `{"480p": msg_id, "720p": msg_id, "1080p": msg_id}`
- Default play message = `720p` variant if present, else `messageId`

### 2. Multi-quality storage metadata

New column: `public_titles.telegram_variants` (JSON text).

- Distinct from `stream_variants` (proxy CDN URLs)
- Bot quality buttons and register bridge read this map
- `channel_message_id` remains the default-quality message (720p)

### 3. Bot delivery path (POC)

On reel code resolve (`discovery.deliver_film`):

1. If `get_watchable_public_title` returns `source_type=telegram` → `copy_message` to DM
2. Apply entitlement gate (`CHANNEL_GATED` → join channel UX + `gate_intent`)
3. Inline quality buttons (`fq:{tezkino_id}:{quality}`) when multiple variants exist
4. Fallback: cinema WebApp button (existing behavior)

Gate resume (`gate_watch`): prefer `copy_message` over cinema link when telegram-backed.

### 4. TOON caption v:2

Storage post captions: vertical human block + stacked TOON v:2 (`dir`, `rating`, `pub`, `src:asilmedia`, `likes`, `dislikes`, `msg_id`).

### 5. Production backfill (content_codes)

Before batch upload, mint reel codes on production core store:

```bash
DB_URL="$CORE_DATABASE_URL" python3 scripts/backfill_content_codes.py --dry-run
DB_URL="$CORE_DATABASE_URL" python3 scripts/backfill_content_codes.py
DB_URL="$CORE_DATABASE_URL" python3 scripts/backfill_content_codes.py --verify
```

## POC register (local)

```bash
export ADMIN_TOKEN=...
python3 scripts/poc_register_am18427.py
```

## E2E smoke checklist

| Step     | Command / action                   | Expected                                    |
| -------- | ---------------------------------- | ------------------------------------------- |
| Register | `poc_register_as18427.py`          | `sourceType=telegram`, variants set         |
| Catalog  | `GET /api/catalog/code/18427`      | `source_type=telegram`, `direct_code=59381` |
| Bot      | Send `59381` to bot                | Video DM + quality row                      |
| Gate     | Non-member → join → auto resume    | copy after join                             |
| Play     | `POST /v1/ticket` + `GET /v1/play` | HTTP 206 telegram stream                    |

## Batch migration pipeline (phase 2)

Orchestrator: `scripts/batch_telegram_migrate.py` · core: `core/services/telegram_migration/`

```bash
python3 scripts/batch_telegram_migrate.py inventory --limit 20
python3 scripts/batch_telegram_migrate.py run --tezkino-id as-18427 --dry-run
ADMIN_TOKEN=... API_BASE=http://127.0.0.1:8100 python3 scripts/batch_telegram_migrate.py run --limit 5 --resume
python3 scripts/batch_telegram_migrate.py status
```

State: `data/migration/telegram/state.jsonl` · work: `data/migration/telegram/work/` (gitignored).

## Out of scope (post-POC)

- Full ~10k unattended run (ops scheduling, VPS disk, rate limits) — tooling ready, ops TBD
- > 4 GB transcode policy automation (`--allow-transcode` optional)
- Production VPS cutover (see `deploy/vps/`)

## Consequences

- Proxy rows can be migrated in place via register (no manual SQL)
- Bot and cinema can coexist during migration (proxy fallback until register)
- `telegram_variants` must be kept in sync on re-upload per quality
