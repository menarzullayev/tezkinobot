# Tezkino platform — module status

**Sana:** 2026-07-17 · Arxitektura: modulli platforma umumiy `core/` domeni ustida (ADR-006). Bu jadval
har modulning holati, asosiy endpointlari va egasini ko'rsatadi.

| Modul | Holat | Asosiy yuza | ADR/izoh |
|---|---|---|---|
| **Catalog** | ✅ Built | `GET /api/catalog` (browse/filter/sort/paginate), `/search`, `/random`, `/code/{n}`, `/{id}` | ADR-006/007; core `media_queries` ustida; published-only; auth-gated |
| **Search** | ✅ Built | `GET /api/catalog/search?q=` | ADR-007 substring ILIKE (dev=prod parity) |
| **Admin Panel** | ✅ Built | `GET/POST /api/admin/catalog`, `PATCH/DELETE /{id}`, `POST /{id}/publish` | ADR-008; core `admin_queries`; `require_admin` (ADMIN_TOKEN, constant-time, fail-closed) |
| **Authentication** | ✅ Built + hardened | JWT (`/api/auth/*`), login-code (TV), `auth_session` global-logout | SEC1 (prod secret fail-fast), SEC2 (ver fail-safe), SEC7 (code sweeper+rate-limit) |
| **File Manager** | ✅ Built | `/api/files/*`, `/api/folders/*` (folders/files/watch-progress) | AUD-C/D fixed (recursive reparent, direct count) |
| **Streaming** | ✅ Built | `/v1/*` public HMAC ticket + MTProto Range | SEC (constant-time admin compare) |
| **Telegram Bot** | ✅ Built | aiogram/Pyrogram file-manager bot | mirrors identity to core (Strangler) |
| **Web / Mini App** | 🟡 Exists (frontend) | `platform/web` Vite SPA + Telegram WebApp | **Katalog/Admin API'larini hali iste'mol qilmaydi** (frontend wiring — keyingi) |
| **API** | ✅ Built | FastAPI app, CORS, security headers, rate-limit | observability + `/livez` `/readyz` |
| **Background Workers** | ✅ Built | in-process periodic (login-code sweeper) | `app/workers.py`; SEC7 |
| **Observability** | ✅ Built | `/livez`, `/readyz` (platform DB + core store), request-id access log | prod-readiness |

## Infra / release
- **CI:** core (ruff/mypy/pytest) · platform (ruff/pytest) · postgres migration+ORM smoke · **docker-build+boot smoke**.
- **Deploy:** `platform/docker-compose.yml` (db + backend + web); backend image **builds+boots verified** (py3.12, core included, HEALTHCHECK, `ENVIRONMENT` prod fail-fast).
- **Migrations:** core + platform alembic (ikki alohida store, ADR-004/006), Postgres+SQLite round-trip.

## Ochiq (keyingi ish)
- **Frontend wiring:** Web/Mini App katalog+admin API'larini iste'mol qilsin (yangi Catalog UI).
- **Security backlog:** SEC3 (verify-code brute-force), SEC4 (proxy IP), SEC5 (token TTL/query-param), SEC6 (refresh rotation), SEC8/9 — ba'zilari mahsulot/deploy qaroriga bog'liq (`docs/process/security-findings.md`).
- **Perf:** PERF-search (opt-in `pg_trgm`), AUD-H (tv breadcrumb N+1) — YAGNI/deferred.
- **CD:** registry push + deploy pipeline (infra secrets kerak — Product Owner/devops).
