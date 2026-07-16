# Architecture Audit — after Sprint 1 (core extraction)

**Sana:** 2026-07-16 · **Ko'lam:** `tezkinobot/` repo (core, platform/backend, stream-proxy, scripts, src). Legacy `tezkino-legacy` — alohida reference repo. **Faqat findings + tavsiyalar; kod o'zgartirilmadi.**

## Xulosa (bir qarashda)

| Kriteriya | Holat |
|---|---|
| Transport leakage into `core/` | ✅ **Toza** |
| `core/` dependency direction (inward-only) | ✅ **Toza** |
| Circular imports (`core/`) | ✅ **Toza** (fresh-import verified) |
| Duplicated models | ⚠️ **Bor** (reconciliation targeti) |
| Duplicated business logic | ⚠️ **Bor** (3 ta implementatsiya) |
| Dead / vendored legacy code | ⚠️ **Ba'zi** (`patch.py`, dirty tree) |

`core/` paketi arxitektura jihatdan sog'lom. Barcha muammolar **core↔platform chegarasida** (Sprint 1.9+ hal qiladi) va **repo gigienasida**.

## Findings

### ✅ F-A: `core/` transport-toza (leakage yo'q)
`core/` da `aiogram`/`fastapi`/`pyrogram` importi **yo'q** (grep + subprocess import-purity testi). ADR-001 bajarilgan.

### ✅ F-B: `core/` dependency direction toza
`core/` `platform`/`stream-proxy`/legacy'ni import qilmaydi — faqat SQLAlchemy/pydantic (inward). Fresh-interpreter import **atsiklik** (circular yo'q).

### ⚠️ F-C: Duplicated models (HIGH) — reconciliation targeti
| Domen | `core/` | `platform/backend/app/models.py` |
|---|---|---|
| Identity | `User` (telegram_id PK) | `User` (id PK + telegram_id) — **dublikat** |
| Resume | `ResumePosition` | `WatchProgress` — **dublikat** (CONSTITUTION §2 buzilishi) |
| Media | `MediaContent`/`Movie`/... | `PublicTitle` — qisman ustma-ust |
| Registry | core `DeclarativeBase` | platform `DeclarativeBase` — **ikki alohida Base** |

→ Sprint 1.9 (ADR-004) buni hal qiladi. Hozircha `bitta manba` (§2) buzilgan.

### ⚠️ F-D: Duplicated business logic (HIGH) — 3 implementatsiya
Bir xil find/watch/user domeni **uch joyda**: (1) legacy aiogram (`tezkino-legacy`, external), (2) `core/db/queries` (yangi, kanonik), (3) `platform/backend` routers/services/`bot.py`/`public_titles.py` (o'z DB query'lari — `select()/session.execute()`). Platform hali `core/` ni chaqirmaydi (integratsiya yo'q). → Sprint 2.0/2.1 platformni core'ga o'tkazishi shart.

### ⚠️ F-E: Migration governance + DB-dialect (CRITICAL/HIGH)
- **DB-dialect split (CRITICAL):** `core/` Postgres-only (FTS `to_tsvector` GIN, `postgresql.ENUM`, `TABLESAMPLE`); `platform` default **SQLite** (`config.py:50`). core platform default DB'da ishlamaydi.
- **Migration governance (HIGH):** platform'da **alembic yo'q**; core alembic bilan. Ikki `Base` registry uchun yagona `users` migration egaligi hal qilinmagan.

### ⚠️ F-F: Vendored/dead code + hygiene (MEDIUM)
- `platform/backend/app/patch.py` — **vendored Pyrogram monkeypatch** (pyromod/pyropatch copy: conversation listeners). Maintenance debt (upstream'dan uzilgan copy).
- **Dirty working tree:** `platform/backend/`da +1043/−715 uncommitted (21 fayl). Nima live/dead — noaniq; reversible ish uchun to'siq.
- **Uch Telegram transport:** aiogram (legacy) · Pyrogram (platform) · MTProto (stream-proxy). Konsolidatsiya nomzodi.

### ✅ F-G: Circular imports (platform — tekshirilmadi)
`core/` atsiklik. `platform` dirty + SQLite sabab bu muhitda toza import qilinmadi — Sprint 1.9 Postgres/clean-tree'dan keyin qayta tekshirilsin.

## Tavsiyalar (sprint bo'yicha)
1. **Darhol (gigiena):** dirty tree'ni disposition qil (commit/stash) — reversible ish uchun shart.
2. **Sprint 1.9 (ADR-004):** platform→Postgres (dev); identity reconciliation (surrogat-saqlash, non-breaking); `WatchProgress`→`ResumePosition`; `auth_version`→`auth_session`; platform alembic + core externally-managed.
3. **Sprint 2.0/2.1:** platform/bot query'larini `core/` ga o'tkaz (F-D dedup); endpoint/handler kontraktlari o'zgarmaydi + regression.
4. **Backlog:** `patch.py` — upstream pyromod'ga qайt yoki izolyatsiya; uch-transport konsolidatsiyasini baholash.
