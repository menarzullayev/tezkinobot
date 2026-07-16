# core/ — Tezkino domain core

Transport-mustaqil biznes-mantiq (Sprint 1.8). Legacy `tezkino-legacy` dan ajratilgan. Chegara: `docs/adr/ADR-002-*`,
qarorlar: `docs/adr/ADR-003-*`, analiz: `docs/architecture/core-extraction/`, reja: `docs/superpowers/plans/2026-07-16-tezkino-core-extraction.md`.

## Qat'iy qoidalar
- `core/` `aiogram`/`fastapi` import QILMAYDI (ADR-001). Guard: `core/tests/test_import_purity.py`.
- Bir tomonlama bog'liqlik: `platform/backend` va bot → `core/` chaqiradi; core hech qachon aksincha.
- Entitlement/to'lov core'da YO'Q — API-layer `EntitlementService` (ADR-003 D2). Core sof content-serving.
- `users` core-owned (`telegram_id` PK); Preferences OUT (ADR-003 D3).
- `core/` o'z `DeclarativeBase`/`MetaData`'si (`core/db/models/base.py`, ADR-003 D1) — legacy/platform Base'dan mustaqil.

## Tuzilma
- `db/models/` — `base` (Base+AuditMixin), `enums` (faqat media), `user` (ozg'in identity), `media`, `library` (Favorite/ResumePosition).
- `db/queries/` — find/watch reads (audit-decoupled, bare re-raise, aiogram-siz).
- `db/session.py` — lazy async engine/session (driver import paytida kerak emas).
- `config/settings.py` — DB/pagination/i18n subset.
- `schemas/` — content DTO'lari.
- `alembic/` — baseline migratsiya (9 IN jadval + enum TYPE + FTS GIN indeks).

## Test / DoD gate'lar
Repo ildizidan: `python3 -m pytest core/tests -q` · `ruff check core/` · `mypy core/`.
- **metadata-equality:** `set(Base.metadata.tables) == 9 IN` (`test_metadata_gate.py`).
- **configure_mappers:** dangling `back_populates` yo'q.
- **import-purity:** subprocess — `aiogram`/`fastapi` yo'q (`test_import_purity.py`).
- **migration:** struktura + enum CREATE/DROP TYPE + FTS indeks (`test_migration_smoke.py`).
- To'liq alembic `upgrade→downgrade→upgrade` round-trip — Postgres-CI (`docs/process/definition-of-done.md`).

## Platform reconciliation (keyingi ish, ADR-003)
`platform/backend` lokal `User`(id-PK) → core.users'ga FK; `auth_version` platform auth jadvaliga; `WatchProgress` → core resume. Bu Sprint 1.8 core paketiga kirmaydi.
