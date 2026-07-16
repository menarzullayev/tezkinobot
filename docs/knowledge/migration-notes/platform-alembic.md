# Platform migration governance (alembic) — H4

**Sana:** 2026-07-17 · **Manba:** tech-debt H4 · **Bog'liq:** ADR-004 (separate core store), ADR-006 (modulli platforma)

## Nima o'zgardi
`platform/backend` endi **alembic** bilan sxema versiyalanadi (avval faqat `init_db()` → `Base.metadata.create_all`).
Baseline: `platform/backend/alembic/versions/0001_platform_baseline.py` — 7 platforma jadvali
(`users, folders, files, watch_progress, login_codes, public_titles, auth_sessions`).

- **DB-flexible:** oddiy tiplar (enum/FTS yo'q) → SQLite/Postgres/MySQL. SQLite uchun `batch_alter_table`.
- **Reversible:** `upgrade → downgrade → upgrade` round-trip testi SQLite'da (`tests/test_migration_roundtrip.py`).
- **No-drift:** `alembic check` — baseline model'lar bilan to'liq mos ("No new upgrade operations detected").

## Chegara: core ALOHIDA (externally-managed)
Platform alembic **faqat platforma jadvallariga** tegadi. `core/` katalog jadvallari
(`mediacontent, media_files, episodes, favorites, resume`) — alohida store, `core/alembic` bilan boshqariladi
(ADR-004/006). `env.py` `target_metadata = platform Base.metadata` — core Base import qilinmaydi, shuning uchun
autogenerate core jadvallarini ko'rmaydi (drift yo'q).

## Foydalanish (repo ildizidan)
```bash
# yangi/bo'sh DB — jadvallarni yaratadi
DATABASE_URL="sqlite:///./data/tezkino.db" python3 -m alembic -c platform/backend/alembic.ini upgrade head

# model o'zgargach — yangi migratsiya (ko'rib chiqing!)
python3 -m alembic -c platform/backend/alembic.ini revision --autogenerate -m "<tavsif>"

# drift tekshirish (model vs DB)
python3 -m alembic -c platform/backend/alembic.ini check
```
`DATABASE_URL` berilmasa `app.config` default'i (`sqlite:///./data/tezkino.db`) ishlatiladi.

## ⚠️ MAVJUD DB (create_all bilan yaratilgan) — `stamp`, `upgrade` EMAS
Ishlab turgan deploylarda jadvallar allaqachon `create_all` bilan yaratilgan. Ularда `upgrade head`
"table already exists" bilan sinadi. Buning o'rniga bir marta **stamp**:
```bash
DATABASE_URL="<prod-url>" python3 -m alembic -c platform/backend/alembic.ini stamp head
```
Bu DB'ni "baseline'da" deb belgilaydi (DDL ishlatmaydi). Shundan keyin kelgusi migratsiyalar normal `upgrade` bilan.

## Go-forward (keyingi, alohida commit + devops kordinatsiya)
- `init_db()`'dagi `create_all` → deploy start'da `alembic upgrade head`ga o'tkazish (sxema yagona manba: alembic).
  Hozir **o'zgartirilmadi** (startup buzilmasin; reversible/inkremental). Backlog: H4-followup.
- Platform test/CI'ga `alembic check` drift-gate qo'shish.

## Nega server_default yo'q
Model'lar `created_at`/`updated_at`'ни Python-side `default=utcnow` bilan to'ldiradi (server_default emas), shuning
uchun baseline'da ham server_default yo'q — model bilan mos (autogenerate `check` toza). Bu ORM-orqali yozishda to'g'ri;
agar kelajakda DB-side default kerak bo'lsa, alohida migratsiya + model o'zgarishi.
