# Tezkino core/ Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline, sequential) to implement task-by-task. Steps use checkbox (`- [ ]`) tracking.

**Goal:** Extract the domain layer from `tezkino-legacy` into a new, transport-independent `core/` Python package that serves the 3 Sprint-1 JTBD (find / watch / resume+favorites), with a green import-purity test and the ADR-003 DoD gates passing.

**Architecture:** `core/` owns its own SQLAlchemy `DeclarativeBase`/`MetaData` (ADR-003 D1). It contains only IN domain: media models, thin core-owned `User`, net-new `Favorite`/`ResumePosition`, media enums, content/find/watch queries (audit-decoupled), content schemas, and a DB-config subset. NO aiogram/fastapi import (ADR-001). NO entitlement/CanWatch surface (ADR-003 D2). Consumers (`platform/backend`, future bot) call `core/` one-way.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0 (async, asyncpg), Pydantic 2 + pydantic-settings, Alembic, pytest. Deps exclude aiogram/fastapi/APScheduler.

## Global Constraints (ADR-001/002/003 + CONSTITUTION)
- `core/` MUST NOT import `aiogram` or `fastapi` (import-purity test enforces).
- `IN_TABLES = {mediacontent, movies, series, cartoons, media_files, episodes, users, favorites, resume}` — `assert set(core Base.metadata.tables) == IN_TABLES`.
- OUT classes physically absent from core: `Rating`, `SearchHistory`, `Tag`, `UserPreferences`, and all `system.py` models. OUT relationship strings stripped, else `configure_mappers()` fails.
- Media enums only: `MediaContentType`, `MovieFileType` (NO `ContentRating`/`PaymentStatus`/`NotificationType`/`FeedbackStatus`/`PermissionLevel`/`LogType`).
- `users` PK = `telegram_id` (core-owned); AuditMixin FK → `users.telegram_id`.
- Query reads: audit-decoupled — `except` → bare `raise` (no `handle_query_exception`/audit import); no `aiogram` FSM.
- Every task = small reversible commit(s). Prefix `feat(core)` / `test(core)` / `chore(core)`.
- Legacy source (READ-ONLY): `/home/nsn/Telegram/tezkino-legacy`.

---

### Task 0: Package scaffold + tooling
**Files:** Create `core/pyproject.toml`, `core/__init__.py`, `core/README.md`, `core/tests/__init__.py`, `core/tests/conftest.py`.
- pyproject: deps `sqlalchemy[asyncio]>=2.0`, `asyncpg`, `pydantic>=2`, `pydantic-settings`, `alembic`, `loguru`; dev `pytest`, `pytest-asyncio`, `ruff`, `mypy`. Package = `core`.
- conftest sets test env vars (`DB_URL=postgresql+asyncpg://t:t@localhost/t`, etc.) at import top so `core.config` loads under pytest without a real DB.
- Test: `core/tests/test_smoke.py::test_import_core` — `import core` succeeds.
- Commit: `chore(core): package scaffold + pytest/ruff/mypy config`.

### Task 1: Own Base + AuditMixin
**Files:** Create `core/db/__init__.py`, `core/db/models/__init__.py` (empty for now), `core/db/models/base.py`; Test `core/tests/db/test_base.py`.
- `base.py`: adapt legacy `base.py` verbatim — `class Base(DeclarativeBase)` + `AuditMixin` (created_at/updated_at + created_by/updated_by FK `users.telegram_id`). This is the CORE registry.
- Test: `Base.metadata.tables == {}` on fresh import (no model modules imported yet); `AuditMixin` has the 4 columns.
- Commit: `feat(core): own DeclarativeBase + AuditMixin`.

### Task 2: Config subset
**Files:** Create `core/config/__init__.py`, `core/config/settings.py`; Test `core/tests/config/test_settings.py`.
- Trimmed `Settings(BaseSettings)`: DB_* (URL/host/port/user/password/name/schema/pool*/echo/isolation), pagination (`MAX_PAGE_LIMIT`, `FILMS_PER_SEARCH_PAGE`), i18n (`DEFAULT_LANGUAGE`, `SUPPORTED_LANGUAGES`). NO bot/webhook/sentry/scheduler/broadcast/feedback. Keep the list-from-JSON validator for `SUPPORTED_LANGUAGES`.
- Test: with env set, `settings.DB_URL` present, `settings.SUPPORTED_LANGUAGES == ["uz","ru","en"]`; assert no `BOT_TOKEN` attr.
- Commit: `feat(core): DB/pagination/i18n config subset`.

### Task 3: Session/engine
**Files:** Create `core/db/session.py`; Test `core/tests/db/test_session.py`.
- Adapt legacy `session.py`: import core `Base` + core `settings`; keep `get_db_url()` (schema handling), `engine`, `AsyncSessionLocal`, `get_async_session()`. Replace `loguru` with `loguru` (keep) — no aiogram/fastapi. Drop the FastAPI-comment in docstring.
- Test: `get_db_url()` returns a string containing the DB name; `AsyncSessionLocal` is an `async_sessionmaker` (no DB connection made).
- Commit: `feat(core): async engine + session factory`.

### Task 4: Media enums only
**Files:** Create `core/db/models/enums.py`; Test `core/tests/db/test_enums.py`.
- Copy enum mixins (`DisplayEnumMixin`, `IntEnumWithMeta`, `StrEnumWithMeta`) + ONLY `MediaContentType`, `MovieFileType`.
- Test: `MediaContentType.MOVIE.value == "movie"`; `MovieFileType.VIDEO`; assert module has no `ContentRating`/`PaymentStatus`/`LogType`.
- Commit: `feat(core): media enums (MediaContentType, MovieFileType)`.

### Task 5: Thin core-owned User
**Files:** Create `core/db/models/user.py`; Test `core/tests/db/test_user_model.py`.
- Thin `User(Base, AuditMixin)`: `telegram_id` (BigInteger PK, autoincrement=False), identity fields (username, first_name, last_name, language_code), `is_active` (bool). Relationships `favorites`, `resume` (to net-new, added in Task 7 via string refs). ZERO OUT relationships (no subscriptions/transactions/ratings/notifications/feedbacks/preferences/audit_logs/user_activities/search_history). NO `get_localized_text`.
- Test: `User.__tablename__ == "users"`; PK is `telegram_id`; assert no `subscriptions`/`preferences` attribute on mapper.
- Commit: `feat(core): thin core-owned User (telegram_id PK)`.

### Task 6: Media models (stripped)
**Files:** Create `core/db/models/media.py`; Test `core/tests/db/test_media_models.py`.
- Copy `MediaContent`/`Movie`/`Series`/`Cartoon`/`MediaFile`/`Episode`. STRIP: `ratings`/`search_history`/`tags` relationships; DO NOT copy `Rating`/`SearchHistory`/`Tag` classes. Enum columns use `create_type=False` (baseline owns CREATE TYPE).
- Test: all 6 classes importable; `configure_mappers()` succeeds (no dangling back_populates); assert `Tag`/`Rating`/`SearchHistory` not defined in module.
- Commit: `feat(core): media models (Content/Movie/Series/Cartoon/MediaFile/Episode)`.

### Task 7: Net-new Favorite + ResumePosition
**Files:** Create `core/db/models/library.py`; Test `core/tests/db/test_library_models.py`.
- `Favorite(Base, AuditMixin)`: `id` PK, `user_telegram_id` FK→`users.telegram_id`, `mediacontent_id` FK→`mediacontent.id`, unique(user, content), created_at. `ResumePosition(Base, AuditMixin)`: `id` PK, user FK, content FK, `episode_id` (nullable FK), `position_seconds` int, `updated_at`. Add `favorites`/`resume` relationships back on User (string refs).
- Test: tables `favorites`, `resume` register; FKs point at `users.telegram_id`; `configure_mappers()` OK.
- Commit: `feat(core): net-new Favorite + ResumePosition (FK core.users)`.

### Task 8: Trimmed model barrel + metadata gate
**Files:** Modify `core/db/models/__init__.py`; Test `core/tests/db/test_metadata_gate.py`.
- Barrel re-exports ONLY IN classes.
- Test (ADR-003 DoD): import all models, `assert set(Base.metadata.tables) == {"mediacontent","movies","series","cartoons","media_files","episodes","users","favorites","resume"}`; `configure_mappers()` passes.
- Commit: `test(core): metadata-equality + configure_mappers gate`.

### Task 9: Content schemas
**Files:** Create `core/schemas/__init__.py`, `core/schemas/content.py`; Test `core/tests/schemas/test_content.py`.
- Copy content DTOs (`MediaContentDisplay` etc.) from legacy `schemas/content.py`; strip FastAPI response envelopes (`BaseResponse`/`ErrorResponse`) and any non-content schema. ORM-mode base kept.
- Test: a `MediaContentDisplay.model_validate(...)` round-trips a dict.
- Commit: `feat(core): content schemas (DTOs)`.

### Task 10: Find/watch queries (audit-decoupled)
**Files:** Create `core/db/queries/__init__.py`, `core/db/queries/media_queries.py`, `core/db/queries/episode_queries.py`, `core/db/queries/media_file_queries.py`, `core/db/utils/query_utils.py`; Test `core/tests/db/test_queries_import.py`.
- Adapt legacy content queries: keep find (`search`, `get_by_numeric_id`, genre/year/type), watch (`get_media_files_for_content`, episode lookups). REMOVE `handle_query_exception`/`add_audit_log*` import; rewrite `except` → bare `raise`. `query_utils` keeps only `normalize_search_query` (+ a non-audit `get_object_or_none` if needed). NO aiogram.
- Test: import all query modules; assert `audit_queries`/`aiogram` not in their imports (source grep in test).
- Commit: `feat(core): find/watch queries (audit-decoupled, no aiogram)`.

### Task 11: Import-purity test (the KPI)
**Files:** Test `core/tests/test_import_purity.py`.
- Import `core.db.models`, `core.db.queries`, `core.db.session`, `core.schemas.content`, `core.config.settings`; assert `aiogram` and `fastapi` NOT in `sys.modules`.
- Commit: `test(core): import-purity — core loads without aiogram/fastapi`.

### Task 12: Alembic baseline migration
**Files:** Create `core/alembic.ini`, `core/alembic/env.py` (target_metadata = core Base.metadata), `core/alembic/script.py.mako`, `core/alembic/versions/0001_core_baseline.py`; Test `core/tests/test_migration_smoke.py`.
- Baseline creates the 9 IN tables. Hand-write: enum `CREATE TYPE` (media enums) in `upgrade`, `DROP TYPE` in `downgrade`; the FTS functional GIN index `ix_mediacontent_fts = to_tsvector('...', title||' '||description)` via `op.create_index(..., postgresql_using='gin')`; `downgrade` drops it.
- Test: the migration module imports; `upgrade`/`downgrade` are callable. (Full up→down→up round-trip is a Postgres-CI DoD, documented in `definition-of-done.md`.)
- Commit: `feat(core): alembic baseline (9 tables + FTS index + enum DROP TYPE)`.

### Task 13: core/CLAUDE.md + full validation
**Files:** Create `core/CLAUDE.md`; run all core tests.
- CLAUDE.md: core rules (no aiogram/fastapi, one-way dependency, DoD gates).
- Run: `cd core && pytest -q` — all green.
- Commit: `docs(core): core/CLAUDE.md + Sprint 1.8 extraction complete`.

## Self-Review
- **Coverage:** ADR-003 D1 (own MetaData: T1/T8) · D2 (no entitlement: absent by construction, verified T11) · D3 (users core-owned: T5, favorites/resume T7). Boundary-map IN set: models T5/T6/T7, queries T10, schemas T9, config T2/T3. DoD gates: metadata-equality T8, configure_mappers T6/T8, import-purity T11, round-trip/FTS/enum-DROP-TYPE T12.
- **Non-goals excluded:** ContentRating/payment/rating/tag/preferences — enforced by T4 (enums), T6 (no OUT classes), T8 (metadata gate).
- **Deferred (not this plan):** platform reconciliation (User/WatchProgress dedup, auth_version, FK re-point) — separate follow-on per ADR-003.
