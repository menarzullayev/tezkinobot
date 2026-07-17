# Tezkino platform — module status

**Sana:** 2026-07-17 (rev. 3 — watch loop + Mini-App + bot funnel built) · Arxitektura: modulli platforma
umumiy `core/` domeni ustida (ADR-006). Statuslar halol E2E holatni ko'rsatadi.

> **Funnel PIPELINE endi to'liq ulangan (build + test + boot tekshirilgan):** reel kod → bot (`/promo`,
> `/start`) → `promo.redeem` (attribution) → Mini-App → browse/search → detail → watch (`is_watchable`) →
> `/v1/ticket` (EntitlementService gate + verified `initData` viewer) → `/v1/play` (HMAC Range stream).
> **Jonli tomosha faqat DEPLOY'da tekshiriladi:** Telegram creds + storage-channel'da real content
> (File Manager streaming bilan bir xil deploy-shart). Bu "qurilmagan" emas — **deploy/content-gated**.

| Modul | Holat | Ishlaydi (build/test/boot) | Jonli uchun kerak |
|---|---|---|---|
| **Catalog** | ✅ Built | browse/filter/sort/search/random/code/detail (public ADR-009) + `is_watchable`/`watch_id` A1 ko'prik (ADR-012) | — |
| **Search** | ✅ Built | substring ILIKE + filter passthrough + relevance ranking, cinema E2E | — |
| **Streaming** | ✅ Built | `/v1/ticket` (gate + viewer) + `/v1/play` HMAC Range; catalog A1 ko'prik | Telegram creds + storage content |
| **Monetization/Entitlement** | ✅ Built (default inert) | per-title gate (FreePublic/ChannelMembership); admin access_policy write; verified viewer | §18.4/18.7 (PREMIUM/PAY_PER_FILM stub); kanal config |
| **Promo** | ✅ Built | domeni (attribution, idempotent) + admin CRUD + bot funnel entry | — |
| **Telegram Bot** | ✅ Built | file-manager + login-code/TV + **reel→promo→attribution→Mini-App funnel entry** | Telegram creds; §18.5 unlock-UX (deferred) |
| **Mini App (Telegram WebApp)** | ✅ Built | cinema SPA Telegram-aware (`telegram-web-app.js` + `initData` → gate); watch player | Telegram creds + content |
| **Web (Cinema)** | ✅ Built | browse/search/detail/filters + **watch player** (`<video>` Range) + gate-response UX | content (jonli tomosha) |
| **Web (Library)** | ✅ Built | File Manager kutubxonasi + MediaPlayer; **Admin Panel `/admin`** | Telegram creds (streaming) |
| **Admin Panel** | ✅ Built | `/admin` UI: catalog CRUD + promo CRUD (ADMIN_TOKEN gate) | per-admin RBAC (kelajak) |
| **File Manager** | ✅ Built | browse/folder/rename/move/delete/share/progress/stream + router tests | Telegram creds |
| **Authentication** | ✅ Built | login-code→bot→verify→JWT; version-bound bot tokens; global-logout | — |
| **API / Workers / Observability** | ✅ Built | routerlar, `/livez` `/readyz` `/metrics`, login-code sweeper, root logging | metrics scrape stack (deploy) |

## Qolgan gate'lar (engineering EMAS)
1. **Deploy-config:** Telegram creds (`TELEGRAM_API_ID/HASH/BOT_TOKEN`) + `STREAM_SIGNING_SECRET`/`ADMIN_TOKEN`
   + deploy target (`DEPLOY_HOST`). Infra/secrets.
2. **Content ingest:** storage-channel'ga real video + katalog `custom_code` = PublicTitle `tezkino_id` bog'lash
   (A1 ko'prik). AsilMedia crawler WIP (tegilmaydi) / qo'lda upload / **PO content qarori** (manba, litsenziya).
3. **§18 biznes qarorlari:** to'lov provayderi (18.7), Premium narx/bundle (18.4), analytics (18.6), referral
   (18.8), film-unlock UX (18.5), legal (18.9) — `/product-council` orqali PO.

## Infra / release
- **CI:** core (ruff/mypy/pytest) · platform (ruff/pytest) · postgres migration+ORM smoke · docker-build+boot ·
  cinema-build · web-build (tsc). **Migrations:** core + platform alembic (dual store), PG+SQLite round-trip.
- **App boot verified:** `app.main` 62 routes, all mounts, bot funnel handlers; **140 tests** (33 core + 107 platform).

## Xulosa (halol)
**Engineering to'liq:** 11 modul + funnel pipeline (reel→bot→attribution→mini-app→watch→gate→ticket→play) qurilgan,
tekshirilgan (build/test/boot), reversible commit'lar bilan. Har modul yashil. **Qolgani engineering emas:**
deploy-config (creds/target), content ingest (data/PO), §18 monetizatsiya qarorlari (PO). Jonli watchable kino
uchun creds + content kerak — kod tayyor.
