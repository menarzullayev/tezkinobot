# ADR-004: Platform reconciliation strategy (Sprint 1.9) — ACCEPTED (faza a)

**Sana:** 2026-07-16 · **Yangilandi:** 2026-08-02 · **Holat:** Accepted — identity faza (a) kodda; faza (b) collapse alohida ADR

> Sprint 1.9 maqsadi: yangi transport-mustaqil `core/` ni `platform/backend`ga **tashqi xatti-harakatni
> o'zgartirmasdan** integratsiya qilish. Investigatsiya 4 ta arxitektura nomuvofiqligini aniqladi (dalillar bilan) —
> kod implementatsiyasi shu qarorlar hal bo'lgach xavfsiz boshlanadi. Bu ADR resolutsiyani va reversible bosqichlarni belgilaydi.

## Verified findings (dalillar bilan)

| # | Nomuvofiqlik | Dalil |
|---|---|---|
| F1 | **Dirty working tree** — reversible baseline yo'q | `platform/backend/` da 21 fayl, +1043/−715 commit qilinmagan; HEAD faqat `035bcdc chore(setup): initial commit`. Ya'ni ~1758 qator noma'lum WIP. |
| F2 | **PK/identity konflikti** | core `users` PK = `telegram_id` (BigInteger); platform `User.id` Integer PK (`models.py:26`), `Folder/File/WatchProgress` FK → `users.id` (`:58/:90/:147`). |
| F3 | **Cross-registry + migration governance** | platform `Base` = alohida `DeclarativeBase` (`database.py`); platform'da **alembic yo'q**; core alembic bilan. Bitta `users`ni kim yaratadi/migratsiya qiladi — hal qilinmagan. |
| F4 | **DB-dialect konflikti (fundamental)** | platform default `database_url = "sqlite:///./data/tezkino.db"` (`config.py:50`). core **Postgres-only**: FTS `to_tsvector` GIN, `postgresql.ENUM`, `TABLESAMPLE` — SQLite'da ishlamaydi. |

## Prerequisites (kod implementatsiyasidan OLDIN hal bo'lishi shart)

- **P1 (F1):** dirty tree dispozitsiyasi — ~1758 qator uncommitted platform WIP commit/stash qilinsin. Toza baseline'siz "reversible commit" mumkin emas va reconcile qilinadigan versiya (HEAD vs WIP) noaniq.
- **P2 (F4):** platform dev DB **SQLite → Postgres** ga o'tsin (core Postgres-only). Aks holda core migratsiya/query'lari platformda ishlamaydi. Bu muzokara emas — texnik zaruriyat.
- **P3 (F2/F3):** identity + migration governance qarori (pastda tavsiya).

## Tavsiya etilgan strategiya (non-breaking, anti-corruption)

**Assumption (tasdiqlansin):** core va platform **bitta Postgres DB**ni bo'lishadi (P2 dan keyin). Aks holda cross-registry FK DB darajasida ishlamaydi — app-level reference kerak bo'ladi.

1. **Identity — surrogat `id`ni SAQLA (non-breaking):** platform `users.id` (Integer PK) va mavjud FK'lar (`Folder/File → users.id`) **o'zgarmaydi** → API/behavior saqlanadi. core.users identity uchun **source of truth** bo'ladi; platform User `telegram_id` orqali core.users'ga bog'lanadi (adapter/projection). Ikki fazali: (a) Sprint 1.9 — core.users yonma-yon, `telegram_id` bo'yicha sync/backfill; (b) keyingi sprint — surrogatni collapse (alohida ADR). Sprint 1.9 FAQAT (a) — buzuvchi emas.
2. **`auth_version` → platform auth/session domeni:** yangi platform-owned `auth_session` jadvali (`telegram_id` keyed), `auth_version`ni users'dan ko'chir. core.users auth'ni bilmaydi (ADR-001/003). `auth.py`/`routers/auth.py` (`token_version < user.auth_version`, `+= 1`) shu jadvalga qaraydi.
3. **WatchProgress → core ResumePosition:** adapter bilan read-through/dual-write joriy et → data migratsiya → keyin `WatchProgress`ni retire (reversible: retire oxirgi bosqich). CONSTITUTION §2.
4. **Migration governance:** platform **alembic qabul qiladi**; core-owned jadvallar (`users`, `mediacontent`, ..., `favorites`, `resume`) core baseline bilan yaratiladi, platform migratsiyasi ularni **externally-managed** deб (autogenerate'dan chiqarib) ko'radi. Bitta Postgres DB, ikki alembic head koordinatsiyasi.

## Incremental reversible plan (P1–P3 hal bo'lgach)

Har qadam alohida reversible commit + regression test (Sprint 1.9 talabi):
1. core → platform anti-corruption adapter moduli (`core_adapter.py`) — hech narsani chaqirmaydi (no behavior change); import-smoke test.
2. platform alembic init + core baseline'ni externally-managed sifatida ro'yxatga olish.
3. `auth_session` jadvali + `auth_version` ko'chirish; auth regression testlari (token revocation identical).
4. Identity fazasi (a): core.users sync; platform User read-through core identity'ga; router regressionlari.
5. WatchProgress → ResumePosition adapter + data migratsiya; resume regressionlari; WatchProgress retire.

## Status
**Accepted (faza a — 2026-08-02).** P1/P2/P3 asosan yechilgan (dialect-aware core, platform alembic, `auth_session`, identity adapter).

**Identity faza (a) — TAYYOR:**
- `core_identity.py`: upsert/mirror, overlay (`get_current_user`), boot `backfill_platform_users_to_core`
- Platform `User` = AccountProjection (surrogate `id` FK'lar uchun); SoT = `core.users` (telegram_id PK)
- Test: `platform/backend/tests/test_core_identity_h1.py`

**Identity faza (b) — OCHIQ (breaking):** Folder/File/WatchProgress FK'larini `users.telegram_id`ga ko'chirish yoki bitta `users` jadvali — alohida ADR + migratsiya.
