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
| **Web (Library)** | ✅ Built | `platform/web` React SPA (dark theme) — shaxsiy File Manager kutubxonasi (`library.tezkino.bugvector.uz`) | Catalog API **client layer** qo'shildi (`src/lib/api.ts`, typed hooks) |
| **Web (Cinema) / Mini App** | ✅ Built (build-verified) | `platform/cinema` Vite+React+TS SPA (parchment/terracotta, Newsreader+Manrope) — ommaviy katalog (`tezkino.bugvector.uz`) | ADR-009 public catalog; browse/search/detail/code; `npm run build` yashil + CI job; compose service. **Vizual/pixel polish browserда qolgan** |
| **API** | ✅ Built | FastAPI app, CORS, security headers, rate-limit | observability + `/livez` `/readyz` |
| **Background Workers** | ✅ Built | in-process periodic (login-code sweeper) | `app/workers.py`; SEC7 |
| **Observability** | ✅ Built | `/livez`, `/readyz` (platform DB + core store), request-id access log | prod-readiness |

## Infra / release
- **CI:** core (ruff/mypy/pytest) · platform (ruff/pytest) · postgres migration+ORM smoke · **docker-build+boot smoke**.
- **Deploy:** `platform/docker-compose.yml` (db + backend + web); backend image **builds+boots verified** (py3.12, core included, HEALTHCHECK, `ENVIRONMENT` prod fail-fast).
- **Migrations:** core + platform alembic (ikki alohida store, ADR-004/006), Postgres+SQLite round-trip.

## Ochiq (keyingi ish) — kirish/qaror talab qiladi
- **Cinema frontend (Catalog UI):** yangi yuzasi (`tezkino.bugvector.uz`, parchment dizayn) — dizayn tizimi + vizual tekshiruv kerak. Backend Catalog API + web client **tayyor** (iste'molга tayyor). → frontend specialist / alohida FE sessiya.
- **CD:** registry push + deploy pipeline — infra secrets kerak. → Product Owner/devops.
- **Security backlog:** SEC3 (verify-code brute-force — 8-belgi/lockout, UX+schema qarori), SEC4 (proxy IP — deploy config), SEC5 (JSON endpoint'lar `?token=` qabul qilmasin — auth refactor), SEC6 (refresh rotation — feature). Batafsil: `docs/process/security-findings.md`.
- **Perf:** PERF-search (opt-in `pg_trgm`), AUD-H (tv breadcrumb N+1) — YAGNI/deferred.

## Xulosa
**Backend platforma production-tayyor + tekshirilgan:** barcha API modullari (Catalog/Admin/Auth/FileManager/Streaming/Bot/API/Workers), observability, security (bir necha review), migratsiya (dual-store, PG+SQLite), CI (test/lint/type/migration/**docker-build+boot**), va **tekshirilgan deploy** (image quriladi+ko'tariladi). Ochiq ish — yangi frontend yuzasi, infra secrets, yoki mahsulot qarorlarini talab qiladi.
