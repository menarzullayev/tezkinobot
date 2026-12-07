# Deployment & release runbook

Modular stack (`platform/docker-compose.yml`): **db** (Postgres) · **backend** (FastAPI + bot + core) ·
**web** (library SPA) · **cinema** (public catalog SPA). Backend serves `/api/*` + `/v1/*` (public HMAC stream);
web/cinema are nginx SPAs that proxy `/api` → backend.

## Local (dev)
```bash
cd platform
cp .env.example .env      # fill secrets (see below)
docker compose build      # builds backend (context=repo root, includes core/), web, cinema
docker compose up -d
```
Health: `curl localhost:8000/livez` · `curl localhost:8000/readyz` (→ database + core_store ok).

## Release → CD (automated image publish)
Push a version tag; `.github/workflows/release.yml` builds and pushes all three images to **GHCR** using the
built-in `GITHUB_TOKEN` (no extra secret):
```bash
git tag v1.0.0 && git push origin v1.0.0
```
Produces `ghcr.io/<owner>/tezkino-{backend,cinema,web}:v1.0.0` (+ `:latest`).

## Deploy to a server
The compose services carry both `build:` (dev) and `image:` (prod pull). On the target host:
```bash
export GHCR_OWNER=<owner> IMAGE_TAG=v1.0.0
docker compose -f platform/docker-compose.yml pull
docker compose -f platform/docker-compose.yml up -d
```
**Automated deploy:** set the repo variables `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PATH` and the secret
`DEPLOY_SSH_KEY`. The `deploy` job in `release.yml` (gated on `DEPLOY_HOST`; no-op until set) then SSHes in and
runs the pull+up above on each tag.

## Required config (env / secrets)
| Var | Where | Notes |
|---|---|---|
| `JWT_SECRET` | backend env | **required in prod** — placeholder fails fast (SEC1, `ENVIRONMENT=production`) |
| `ENVIRONMENT` | backend env | **`production` since 2026-07-20** — enables the SEC1 JWT fail-fast + the prod-gated `/getme` sentinels. Verified: boots, `/readyz` ready, pool connected, gate + catalog live |
| `ADMIN_TOKEN` | backend env | admin API bearer (empty ⇒ admin API disabled, fail-closed) |
| `STREAM_SIGNING_SECRET` | backend env | public stream HMAC ticket |
| `TELEGRAM_API_ID/HASH/BOT_TOKEN` | backend env | bot/MTProto (app still boots without them — play/bot disabled). aiogram owns updates + pyrotgfork no_updates (hybrid) — one bot token, no getUpdates conflict |
| `ENTITLEMENT_CHANNEL_URL` | backend env | public `https://t.me/...` for the CHANNEL_GATED "Join channel" button (ADR-016); empty ⇒ button hidden |
| `BOT_ADMIN_IDS` | backend env | comma-separated telegram_ids for admin bot commands (`/getme` self-introspection); empty ⇒ fail-closed (denied for everyone) |
| `POSTGRES_PASSWORD` | db + backend | Postgres |
| `DEPLOY_HOST/USER/PATH` (vars) + `DEPLOY_SSH_KEY` (secret) | GitHub repo | activate the automated deploy job |

## Go-live readiness (2026-07-19)

Live-verified: the aiogram+pyrotgfork **hybrid boots healthy** against a real bot (`@tezkinotopbot`) — pool up,
`telegram preflight: token=True pool=True/1 storage=ok`, aiogram polling with **no getUpdates conflict**; all
routers (funnel · File Manager · payments · fallback) + Uzbek i18n load cleanly. Migration head is now **0012_user_language**
(`transactions` + `entitlement_grants` + `users.language`).

> ⚠️ Revision ids must stay **≤32 chars** (`alembic_version.version_num` is `VARCHAR(32)`). SQLite ignores the
> limit; Postgres rejects the migration. Revision `0008` carried a 33-char id and so could never apply on
> Postgres — renamed to `0008_public_title_variants` (2026-07-20). A SQLite DB stamped with the old id needs:
> `UPDATE alembic_version SET version_num='0008_public_title_variants' WHERE version_num='0008_public_title_stream_variants';`

**Bot go-live:** the token/api creds live in `platform/.env` (not `platform/backend/.env`); the backend reads the
`.env` in its working dir — run from `platform/` (compose) or copy the three `TELEGRAM_*` vars into the backend env.

**⚠️ Payments (PAY_PER_FILM/PREMIUM) — DO NOT enable revenue until ALL clear (ADR-018, memory `payments-go-live-blockers`):**
1. Play-time viewer-proof cookie (`<video>` split-origin — anti-sharing lever not yet closed).
2. ~~Legacy Node `stream-proxy` decommissioned~~ — **DONE 2026-07-20.** The directory is deleted (recoverable
   from git history) and the `stream.bugvector.uz` tunnel ingress is removed, so it can no longer be reached
   publicly even if someone starts it. It could mint UNGATED tickets with the same `STREAM_SIGNING_SECRET`.
3. Live bot token + real Stars (invoice handlers are dormant until a purchase trigger).
4. Price / free-limit model — `/product-council` PO sub-decision (§18.4); config default is a placeholder.
The credential-free payments core is built + 3× security-reviewed; paid gates stay deny-stubs (no grant can exist)
until the above land.

## Migrations in production
Core + platform each have alembic (dual store, ADR-004/006). For a fresh DB run `alembic upgrade head`
(core: `DB_URL=…`, platform: `DATABASE_URL=…`); for an existing create_all DB, `alembic stamp head` first
(see `docs/knowledge/migration-notes/platform-alembic.md`). The backend lifespan still uses `create_all` for
dev convenience — switching startup to `alembic upgrade head` is tracked as **H4-f** (needs this deploy step).

## Catalog data
Real content comes from the AsilMedia ingest. For a demo/first-run catalog, seed via the Admin API (idempotent):
```bash
API_BASE=http://localhost:8000 ADMIN_TOKEN=<token> python3 scripts/seed_catalog.py
```
Verified end-to-end: seed → the public cinema (`cinema` nginx → backend → core store) then serves the titles at
`/api/catalog` and `/api/catalog/search`.

## Live topology (2026-07-20)

Public surface is **one site**; the library/admin surface stays internal.

| Host | Served by | Target |
|---|---|---|
| `tezkino.bugvector.uz` | **Cloudflare Pages** (project `tezkino`) | `platform/cinema` build — public cinema **and** the Telegram Mini App |
| `api.bugvector.uz` | cloudflared tunnel | `localhost:8100` — FastAPI backend (`/api`, `/v1`) |
| `library.bugvector.uz` | cloudflared tunnel | `localhost:8790` — File Manager + `/admin` (internal only) |

Deploy the public site (static, survives this machine being off):
```bash
cd platform/cinema
VITE_API_BASE_URL=https://api.bugvector.uz npm run build
npx wrangler pages deploy dist --project-name=tezkino
```
The SPA is split-origin: it calls `VITE_API_BASE_URL` at build time, so the backend must be reachable at
`api.bugvector.uz` and must list `https://tezkino.bugvector.uz` in `CORS_ORIGINS`.

> **Backend port is 8100, not 8000** on this host — `:8000` is occupied by an unrelated Penpot instance.
> Tunnel ingress lives in `/etc/cloudflared/config.yml` (root-owned; a `.bak.<epoch>` copy is kept per edit).

> ⚠️ Consequence of the split-origin move: the public site now needs the backend up. While the tunnel origin is
> a single PC (blocker B2), the catalog goes empty whenever this machine is off. A real deploy target is no
> longer optional.

## B2 — Durable API (VPS) — 2026-08-02

**Holat:** cinema SPA (Pages) PC’siz ishlaydi; API/bot hali shu PC’da → **B2 ochiq**.
**Professional paket:** [`deploy/vps/`](../deploy/vps/README.md) — prod compose, bootstrap, tunnel, backup, cutover checklist.

Qisqa arxitektura:
- `tezkino.bugvector.uz` → Cloudflare Pages (o‘zgarmaydi)
- `api.bugvector.uz` → **24/7 VPS** (Docker: Postgres + backend) + Cloudflare Tunnel
- Eski PC’dagi `tezkino-backend.service` cutover’dan keyin **o‘chiriladi** (ikki bot = conflict)

Cutover uchun operator: VPS IP + SSH (yoki GitHub `DEPLOY_*`). Agent VPS ochmaydi / sir saqlamaydi.
Tavsiya: Hetzner CX22 (yoki teng) Ubuntu 24.04 · 2 vCPU · 4 GB.

Railway/sleep-platformalar Telegram polling uchun **tavsiya etilmaydi**.

## Running the backend as a service (systemd)

The backend must NOT be a shell-launched process — that dies with the terminal and does not survive a reboot,
which silently takes down the bot, the API and (since the split-origin move) the public catalog.

Unit: [`deploy/systemd/tezkino-backend.service`](../deploy/systemd/tezkino-backend.service) — a **user** unit
(least privilege; nothing here needs root). Install:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/tezkino-backend.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now tezkino-backend.service
sudo loginctl enable-linger "$USER"   # start at boot without an interactive login
```

```bash
systemctl --user status tezkino-backend        # state
journalctl --user -u tezkino-backend -f        # logs
systemctl --user restart tezkino-backend       # after a config/code change
```

Design notes (each one is load-bearing):
- **`WorkingDirectory` = `platform/backend`** — `DATABASE_URL`/`CORE_DATABASE_URL` are *relative* sqlite paths
  and the pyrogram session dir resolves from here.
- **`EnvironmentFile` = `platform/backend/.env`** — secrets stay in the 600-mode gitignored file, never inlined
  into the unit. Note this is also the file that must hold the **Tezkino** bot token; `platform/.env` carries a
  different bot's token.
- **Venv lives OUTSIDE the repo** (`~/.local/share/tezkino-backend/venv`, built from `platform/backend/uv.lock` with `uv sync --frozen --no-dev` and `UV_PROJECT_ENVIRONMENT`). A
  repo-local or `/tmp` venv disappears on a clean/prune and takes the service with it.
- **Bound to `127.0.0.1:8100`** — the Cloudflare tunnel is the only public path in. Port 8000 is taken by an
  unrelated Penpot instance on this host.
- `Restart=always` with a 5-in-60s burst limit, so a genuinely broken config fails loudly instead of looping.

Verified: `kill -9` on the main PID → systemd restarts it, `/readyz` returns `ready` with
`pool_connected=true`, `storage_channel=ok`, and aiogram polling resumes.

### Library SPA (File Manager + `/admin`)

Same pattern, second unit: [`deploy/systemd/tezkino-library.service`](../deploy/systemd/tezkino-library.service)
serves `platform/web/dist` on `:8790` via [`deploy/spa_server.py`](../deploy/spa_server.py) (stdlib only — no
venv, nothing to drift).

```bash
cd platform/web
VITE_API_BASE_URL=https://api.bugvector.uz npm run build   # split-origin, same as cinema
cp ../../deploy/systemd/tezkino-library.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now tezkino-library
```

The SPA router owns `/auth`, `/admin` and `/login`, so the server falls back to `index.html` for any path that
is not a real file — without that, a refresh or a deep link 404s.

> The previous server for this port lived in a scratch directory. It was deleted with that directory, the port
> went quiet, and `library.bugvector.uz` served **502** — which silently broke the bot's `/web` login link and
> locked `/admin` out. That is why both the server and the unit are versioned here.

Verified end-to-end after the fix: bot `/web` → `library.bugvector.uz/auth?token=…` (200) → `GET /api/folders`
with that token → 200; without it → 401.

> Still shell-launched: nothing. The remaining single point of failure is that all of this runs on one machine
> behind one tunnel (blocker B2).

## Analytics (ADR-021)

Two layers. The **internal** one is live and is the source of truth; the **external** one is built but inert
until a provider key exists.

| Layer | Where | State |
|---|---|---|
| `analytics_events` table + `app/analytics.py` | platform store, API layer (never core) | **live** |
| retention sweep | `workers.DEFAULT_JOBS` → hourly | **live**, 90-day window |
| external tracker | `cinema/src/lib/analytics.ts` | **inert** — ships nothing without a key |

```bash
ANALYTICS_ENABLED=true        # kill switch; recording is fail-soft either way
ANALYTICS_RETENTION_DAYS=90   # 0 disables the sweep — do not run 0 in production
```

To turn the external layer on, pick a provider, then rebuild the SPA with:

```bash
VITE_ANALYTICS_KEY=<ingest key> VITE_ANALYTICS_HOST=https://<provider-host> \
  VITE_API_BASE_URL=https://api.bugvector.uz npm run build
```

> The key is a **write-only ingest key**, not a secret — it reaches the browser by design. The raw
> `telegram_id` and raw `initData` never leave the device: the only identifier sent is a salted SHA-256 hash
> (ADR-021 privacy boundary, pinned by a test). The transport is a plain JSON POST behind a seam; swapping in
> a provider SDK touches only `send()` in that file.

Recording rules that must survive any future edit: it runs in a **SAVEPOINT** (a failed measurement write must
not poison the caller's session — a measurement bug must never take down the gate) and it **commits**, because
the handlers that emit events run read-only sessions nobody commits and a flush-only row silently vanishes.

## Monitoring
- Liveness: `/livez` (also the container HEALTHCHECK). Readiness: `/readyz` (platform DB + core store).
- Access logs carry `X-Request-ID` (request-id middleware). Errors surface with the request id.

## AsilMedia catalog sync

Host: **local PC** paths in the unit files (`/home/nsn/Telegram/tezkinobot` + user systemd). Not the VPS image.

### Modes

| Mode | Command | What it does |
|------|---------|--------------|
| Incremental (timer default) | `sync_asilmedia.py --pages 3` | RSS + top N pages per category → enrich stale → idempotent ingest |
| Wide one-shot | `sync_asilmedia.py --pages 10` | Same, deeper page scan |
| New-category bootstrap | `sync_asilmedia.py --full-listing-new-cats` | **Not** a full-catalog crawl — only `zarfilm` + `movies-in-english` listing, then enrich pending + ingest |

True all-category crawl is `scripts/crawl_asilmedia.py` (no `--incremental`); long-running and not on the timer.

### Install user units (once)

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/tezkino-asilmedia-sync.service \
   deploy/systemd/tezkino-asilmedia-sync.timer \
   ~/.config/systemd/user/
systemctl --user daemon-reload
# linger so the timer survives logout (usually already on for personal machines)
loginctl enable-linger "$USER"
```

`ExecStart` uses `flock -n …/data/asilmedia/sync.lock` — overlapping runs exit immediately (no double crawl).

### Run / verify

```bash
PY=/home/nsn/.local/share/tezkino-backend/venv/bin/python

# bootstrap missing cats (long) — optional before relying on the timer
$PY scripts/sync_asilmedia.py --full-listing-new-cats

# wide incremental once
$PY scripts/sync_asilmedia.py --pages 10

# daily timer (OnBootSec=15min, OnUnitActiveSec=24h)
systemctl --user enable --now tezkino-asilmedia-sync.timer
systemctl --user status tezkino-asilmedia-sync.timer
journalctl --user -u tezkino-asilmedia-sync.service -n 50

# success signals
tail -n 40 data/asilmedia/sync.log
cat data/asilmedia/last_sync.json   # crawl_rc / ingest_rc / finished_at
```

Checklist: timer `active`; `last_sync.json` recent with `ingest_rc: 0`; lock file absent when idle; disk under `data/asilmedia/` watched (catalog grows). Legal: ADR-013 notice-and-takedown still applies to auto-published proxy titles.

Unit files: `deploy/systemd/tezkino-asilmedia-sync.{service,timer}`.
