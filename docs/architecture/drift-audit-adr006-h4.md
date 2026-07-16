# Architecture Drift Audit — ADR-006 direction + H4 (platform migration governance)

**Sana:** 2026-07-17 · Owner qoidasi (har faza oxirida drift audit). **Faqat findings; kod avtomatik o'zgartirilmadi.**
**Qamrov:** DB-agnostic core, datetime cleanup, ADR-006 (modulli platforma), H4 (platform alembic).

## Yashil holat (tekshirilgan)
- Core: 28 test · ruff toza · mypy toza. Platform: 11 test.
- **Bir tomonlama bog'liqlik:** core `app`/`platform.backend` import qilmaydi (0 ta). ✅
- **Import purity:** core `aiogram`/`fastapi`/`pyrogram` import qilmaydi (0 ta). ✅
- Har ikki migratsiya (core, platform) DB-flexible; round-trip SQLite'da tekshirilgan; `alembic check` drift yo'q.

## Findings

### F1 — Ikki `Base` + ikki alembic (INTENTIONAL, ADR-004/006)
`core.db.models.Base` + `platform.app.database.Base`; `core/alembic` + `platform/backend/alembic`. Bu **ataylab** —
separate core store (Strangler). Tekshirildi: platform `env.py` `target_metadata = platform Base` (core Base import
qilmaydi), core `env.py` faqat core Base. Kesishma yo'q → autogenerate bir-birining jadvalini ko'rmaydi. **Drift emas.**

### F2 — `create_all` + alembic birga yashaydi (TRACKED — H4-f)
Platform `init_db()` hali `Base.metadata.create_all` ishlatadi; alembic ham bor. Ikki sxema-manba bir vaqtda →
kelajakda drift xavfi (kimdir modelni o'zgartirsa create_all ko'radi, alembic migratsiyasiz qoladi). Hozircha zararsiz
(baseline == modellar, `check` toza). Tavsiya: start'ni `alembic upgrade head`ga o'tkazish (H4-f, devops koordinatsiya).

### F3 — Timezone konvensiyasi: core AWARE vs platform NAIVE (LOW — kelajak integratsiya chegarasi)
- **core**: `DateTime(timezone=True)` — timezone-aware (baseline + modellar).
- **platform**: `DateTime` (naive) + `time_utils.utcnow()` (naive-UTC). Ataylab (platform ustunlari naive).

Har biri **ichki izchil**. Ammo ADR-006 bo'yicha platforma **Catalog moduli** core'ni iste'mol qilganда, aware (core)
va naive (platform) chegarasi kesishadi → taqqoslash/serializatsiyada ehtiyot shart. Tavsiya: Catalog integratsiyasида
chegarada normalize qilish; uzoq muddatда platformani aware'ga o'tkazishni ko'rib chiqish (alohida migratsiya). **Hozir
harakat shart emas** — integratsiya boshlanmagan (YAGNI). Backlog nomzodi.

### F4 — Seam holati (Sprint 1.9'dan, o'zgarmagan)
`core_resume.py` hali dead (ADR-005 bo'yicha deferred). `core_identity`/`core_store` dual-write mirror — best-effort.
ADR-006 kontekstida: bu seam'lar Catalog/identity modullari qurilganда qayta ko'riladi. O'zgarish yo'q — kuzatuvda.

## Yangi tech-debt (backlog'ga)
- **H4-f** — create_all → alembic startup (F2). Qo'shildi.
- **F3 nomzodi** — timezone konvensiya farqi (integratsiyada). Hozir past; Catalog moduli boshlanganда backlog'ga rasmiylashtiriladi.

## Xulosa
Faza toza: bir tomonlama bog'liqlik + import purity saqlangan, migratsiyalar reversible/tekshirilgan, ikki-store
ataylab. Ochiq kuzatuvlar: F2 (tracked H4-f), F3 (kelajak integratsiya, YAGNI). Arxitektura drift **nazoratda**.
