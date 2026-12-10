# Tezkino Architecture

> Jonli hujjat — joriy tizim holatini aks ettiradi (2026-07-20). Qarorlar: `docs/adr/`. Kelajak g'oyalar: `docs/rfc/`.
> Modul-darajadagi halol status: [`docs/architecture/module-status.md`](docs/architecture/module-status.md).

## Overview
**Modulli monolit** (microservice EMAS — ADR-006): bitta deployable platforma, ichida aniq chegarali modullar,
hammasi umumiy `core/` domeni ustida. Modullar core'ni **chaqiradi**, aksincha emas.

## Context
Manba: AsilMedia katalogi + Telegram Storage. Foydalanuvchi: o'zbek tomoshabin (Telegram bot + Mini App + web).
Funnel: Instagram → promo kod → bot → access gate → tomosha (BUSINESS.md).

## Repo topologiyasi (haqiqiy)
| Yo'l | Nima | Holat |
|---|---|---|
| `core/` | domen yadrosi — models · queries · schemas · config (transport-mustaqil) | ✅ ajratilgan (ADR-001/002/003) |
| `platform/backend/` | **asosiy mahsulot** — FastAPI + aiogram bot + core | ✅ faol |
| `platform/cinema/` | public kinoteatr SPA (React/Vite) | ✅ faol |
| `platform/web/` | kutubxona SPA + `/admin` panel (React/Vite) | ✅ faol |
| `platform/android/` | TV/Android klient | eksperimental |
| `src/` (root) | eski vanilla-JS demo SPA (Vite, `#/watch/:id`) | ⚠️ legacy — `platform/cinema` uni almashtiradi |
| `stream-proxy/` | eski Node signed-ticket proxy | ⚠️ legacy — dekomissiya ADR-018 blokeri #2 |
| `scripts/` | katalog ingest / seed / setup-validator | ✅ tooling |

> ⚠️ Eski ARCHITECTURE.md "platform Faza 3'da yo'qoladi" degandi — bu **bekor qilingan**. ADR-006 bo'yicha
> platforma **asosiy mahsulot**; File Manager esa mahsulot emas, bitta modul.

## Modullar (ADR-006 maqsad-arxitekturasi)
Papka strukturasi inkremental yetiladi (ADR-006 §4) — modullar hozir asosan `platform/backend/app/` ichida yashaydi:

| Modul | Joylashuv | Mas'uliyat |
|---|---|---|
| **Catalog** | `presentation/api/catalog.py` + core queries | browse · filter · sort · search · random · by-code · detail (public, ADR-009; substring ILIKE, ADR-007) |
| **Streaming** | `presentation/api/streaming.py` · `public_stream.py` · `hmac_sign.py` · `telegram.py` | signed HMAC ticket → MTProto → HTTP Range |
| **Entitlement** | `entitlement.py` · `entitlement_grants.py` | watch-boundary per-title gate (ADR-011); FreePublic · ChannelMembership · Premium · pay-per-film |
| **Payments** | `presentation/bot/payments.py` · migration `0011` | Telegram Stars invoice + grants (ADR-014/018) — **credential-free, deny-stub** |
| **Telegram Bot** | `app/presentation/bot/` (funnel · admin · payments · usersettings · i18n · fallback; file manager in `app/modules/storage/presentation/filemanager.py`) | aiogram (updates) + pyrotgfork (`no_updates`, MTProto 2GB) **hybrid** |
| **Mini App** | `platform/cinema` (Telegram-aware `initData`) | Telegram WebApp yuzasi |
| **Web (Cinema)** | `platform/cinema` | public katalog + player |
| **Web (Library)** | `platform/web` | File Manager kutubxonasi + MediaPlayer |
| **File Manager** | `app/modules/storage/presentation/files.py` · `folders.py` · `filemanager.py` (queries in `app/modules/storage/infrastructure/`) | papka/fayl CRUD · share · progress · stream |
| **Admin** | `presentation/api/admin_catalog.py` · `admin_notify.py` · `promo_admin.py` · `presentation/bot/admin/` | kontent/promo CRUD (`ADMIN_TOKEN`, fail-closed) · bot CONSOLE |
| **Auth** | `auth.py` · `auth_session.py` · `webapp_auth.py` · `core_identity.py` | login-code → bot → JWT; version-bound tokenlar; global-logout |
| **API / Observability** | `main.py` · `observability.py` · `workers.py` | `/livez` `/readyz` `/metrics` · request-id logging · sweeper |

## Data stores
**Ikki alohida store** (ADR-004/006), har birida o'z alembic'i:
- **core store** — `core/alembic.ini` (`DB_URL`): `MediaContent` · `Episode` · `MediaFile` · katalog domeni.
- **platform store** — `platform/backend/alembic.ini` (`DATABASE_URL`): `Folder` · `File` · `WatchProgress` ·
  `transactions` · `entitlement_grants` · `users.language`. Joriy head: **0012_user_language**.

> Alembic revision id'lari **32 belgidan oshmasligi** shart — `alembic_version.version_num` = `VARCHAR(32)`.
> SQLite buni majburlamaydi, Postgres esa migratsiyani rad etadi (0008 aynan shundan sinib turgan edi).

`platform.File` ↔ `core.MediaFile` = storage qatlami, `MediaContent` EMAS (ADR-005).
Katalog↔streaming ko'prigi: `custom_code` ↔ `tezkino_id`, `is_watchable`/`watch_id` (A1, ADR-012).

## Sequence — watch oqimi
```
reel/promo kod → bot /start → promo.redeem (attribution) → Mini App
  → browse/search → detail (is_watchable) → PLAY
  → POST /v1/ticket   [EntitlementService gate + verified initData viewer]
  → GET  /v1/play     [HMAC ticket → MTProto → HTTP Range]
```
Gate rad etsa: CHANNEL_GATED → "Kanalga qo'shilish" (ADR-016) · PREMIUM/PAY_PER_FILM → deny-stub (ADR-018).

## Deployment
`platform/docker-compose.yml`: **db** (Postgres) · **backend** (FastAPI+bot+core) · **web** · **cinema**.
Release: `vX.Y.Z` tag → GHCR image publish + gated SSH deploy. To'liq runbook + env/secrets jadvali +
go-live blokerlari: **[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)**.

## Decision Index
| ADR | Mavzu |
|---|---|
| 001·002·003 | `core/` ajratish: transport-mustaqillik · chegara · MetaData/entitlement/users qarorlari |
| 004 | Platform reconciliation (Strangler — HOW) |
| 005 | `platform.File` ↔ `core.MediaFile` storage qatlami |
| **006** | **Platform target architecture — modulli monolit (TARGET)** |
| 007·009 | Katalog: substring ILIKE qidiruv · public read |
| 008 | Core admin write qatlami |
| 010·011 | Monetizatsiya modeli (Hybrid) · EntitlementService per-title gate |
| 012·013 | Catalog↔Streaming reconciliation · content ingest (hybrid + takedown) |
| 014·018 | To'lov implementatsiyasi · payments un-defer + xavfsizlik prerequisitelari |
| 015·016·017 | "Siz uchun" rail · channel-gate join/verify · first-watch upsell |
| 019 | Bot i18n — gettext/.po |
