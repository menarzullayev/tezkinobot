# Tezkino platform — module status

**Sana:** 2026-07-17 (rev. 2, module-completeness audit) · Arxitektura: modulli platforma umumiy `core/` domeni
ustida (ADR-006). Statuslar 9-agentli completeness audit'idan (backend + frontend E2E tekshiruv) — **halol**
holat, "qurilgan API" emas "ishlaydigan oqim".

> ⚠️ **Asosiy topilma (pastda batafsil):** browsable **Catalog** (core store, metadata) va streamable **content**
> (PublicTitle, storage-channel) ikki **ajralgan** tizim, va katalogda **haqiqiy video yo'q**. Shu sabab
> foydalanuvchi hozir katalogdan filmni **TOMOSHA QILA OLMAYDI** — bu "player yo'q" emas, content-ingest +
> arxitektura ko'prigi masalasi.

| Modul | Holat | Ishlaydi (E2E) | Yetishmaydi |
|---|---|---|---|
| **Catalog** | 🟡 Partial | browse/filter/sort/paginate + search + random + code + detail, cinema SPA'ga to'liq ulangan (public, ADR-009) | detail = **dead-end**: watch tugma o'chirilgan; browse filter UI (genre/year/country/rating — DTO'da bor, ishlatilmagan) |
| **Search** | ✅ Mostly-complete | cinema'da E2E (SearchBar → `/api/catalog/search` substring ILIKE → natijalar) | filter/sort paramlar; relevance ranking (query-layer) |
| **Streaming** | 🟡 Partial | `/v1/ticket`+`/v1/play` PublicTitle HMAC MTProto Range **ishlaydi** (1 title: merlin-65) | katalog bilan **ulanmagan**; katalog filmlarida stream-manba yo'q (message vs telegram_file_id) |
| **Monetization/Entitlement** | ✅ Built (inert) | `EntitlementService` + FreePublic/ChannelMembership gate `/v1/ticket`da; admin access_policy write; verified initData viewer | PREMIUM/PAY_PER_FILM stub (§18.4/18.7); default FREE_PUBLIC → gate inert |
| **Promo** | ✅ Built | PromoCode domeni (attribution, idempotent redeem); admin CRUD (`/api/admin/promo`) | bot redemption wiring (funnel entry) |
| **Admin Panel** | 🟡 Partial (headless) | catalog CRUD + publish + access_policy + promo — hammasi ADMIN_TOKEN API | **admin frontend/UI YO'Q** (faqat curl/Postman) |
| **Telegram Bot** | 🟡 Partial | file-manager (upload/manage/share) + login-code/TV auth E2E | reel→promo→attribution→watch **funnel yo'q**; film'ga yo'naltirish/mini-app launch yo'q |
| **Mini App (Telegram WebApp)** | 🔴 Missing | backend kontrakt tayyor (initData verify + gate) | **client yo'q** — hech kim `telegram-web-app.js` yuklamaydi / initData yubormaydi |
| **Web (Library)** | ✅ Mostly-complete | File Manager kutubxonasi + `<video>` MediaPlayer (Range, resume, PiP) — o'z Telegram fayllari uchun | katalog watch view yo'q; ishlatilmagan catalog hook'lar (dead code) |
| **File Manager** | ✅ Mostly-complete | browse/folder/rename/move/delete/share/progress/stream E2E (Telegram creds bilan) | web upload yo'q (bot-only); copy stub |
| **Authentication** | ✅ Mostly-complete | login-code → bot claim → verify → JWT → session; global-logout | (fixed: 8-char UI cap, folder data-loss, IDOR); dev-debug leftovers |
| **API / Workers / Observability** | ✅ Mostly-complete | routerlar mount, `/livez` `/readyz` `/metrics`, login-code sweeper | root logging config (INFO suppress); metrics scrape stack (deploy) |

## 🔑 Asosiy arxitektura topilmasi — Catalog ↔ Streaming ajralgan + content yo'q

- **Catalog** (core store): `MediaContent` + `MediaFile.telegram_file_id`, `numeric_id` (1001…) — `seed_catalog.py`
  faqat **metadata** yaratadi (media-file/telegram_file_id YO'Q). Browsable, streamable EMAS.
- **PublicTitle** (platform store): `tezkino_id` (`merlin-65`) → `channel_message_id` → storage-channel → MTProto
  Range. Streamable. Ajralgan id-fazo + ajralgan Telegram handle turi (`channel_message_id` vs `telegram_file_id`).
- **Natija:** katalog filmini tomosha qilib bo'lmaydi — (a) ko'prik yo'q (browse↔stream id/handle), (b) katalogda
  haqiqiy video yo'q (ingest — AsilMedia WIP / storage-channel upload).
- **Keyingi:** ADR — streamable birlikni birlashtirish (catalog-native watch path yoki catalog→PublicTitle
  register-on-publish ko'prik) + content-ingest strategiyasi. Bu **texnik** qaror (ADR-004 reconciliation), lekin
  content strategiyasiga (qisman PO/data) tayanadi.

## Infra / release
- **CI:** core (ruff/mypy/pytest) · platform (ruff/pytest) · postgres migration+ORM smoke · docker-build+boot ·
  cinema-build · **web-build** (tsc+vite). **Deploy:** `platform/docker-compose.yml`; backend image builds+boots.
- **Migrations:** core + platform alembic (ikki alohida store, ADR-004/006), Postgres+SQLite round-trip.

## Xulosa (halol)
**Backend API modullari + monetizatsiya mexanizmi solid va tekshirilgan** (Catalog/Search/Admin/Auth/FileManager/
Streaming/Entitlement/Promo/API/Workers, observability, security, dual-store migratsiya, CI). **LEKIN mahsulot
E2E "kino" sifatida ishlamaydi:** katalogdan film tomosha qilib bo'lmaydi (Catalog↔Streaming ajralgan + content
yo'q), admin UI yo'q, mini-app yo'q, bot funnel'i yo'q. Bular ko'p jihatdan **unblocked engineering** (audit:
unblocked gaplar ro'yxati) + bittasi content-ingest bog'liqligi. Batafsil unblocked ish: audit natijasi
(`/workflows` module-completeness-audit).
