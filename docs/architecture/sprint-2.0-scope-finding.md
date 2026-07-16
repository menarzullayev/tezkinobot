# Sprint 2.0 Scope Finding — "bot → core" premisi joriy platformaga mos emas

**Sana:** 2026-07-17 · **Turi:** Architecture finding (owner "stop-on-inconsistency" qoidasi) · **Holat:** ✅ RESOLVED (PO qarori)
**Manba:** kod tekshiruvi (`platform/backend/app/bot.py`, `routers/*`, `core/db/queries/*`).

## ✅ Qaror (Product Owner, 2026-07-17) → [ADR-006](../adr/ADR-006-platform-target-architecture.md)
Joriy platforma **asosiy Tezkino platformasi**ga aylanadi; File Manager — bitta **modul**, mahsulot emas.
Maqsad: modulli platforma (`Catalog · Streaming · Bot · Mini App · Web · File Manager · Admin · API`) umumiy `core/` ustida.
Core katalog ajratilishi **tasdiqlandi** — Catalog moduli uni iste'mol qiladi. "bot → core find/watch" migratsiya emas:
Catalog moduli **net-new** (PO tasdig'i bilan). Faqat qayta ishlatiladigan biznes-mantiq ajratiladi (extract-not-migrate).
Quyidagi tahlil — qaror uchun asos (tarixiy).

## Qisqa
Sprint 2.0 rejasi: *"bot → core find/watch query'lariga o'tsin; bot'dagi takroriy katalog mantiqi olib tashlansin"*.
Lekin **joriy `platform/backend` boti — katalog brauzeri EMAS, u shaxsiy Telegram File Manager**. Bu bot core'ning
`MediaContent` (film/serial) find/watch katalogini umuman ishlatmaydi — demak "olib tashlanadigan takroriy katalog
mantiqi" bu bot'da mavjud emas. Sprint 2.0 premisi **`tezkino-legacy`** (katalog boti) uchun to'g'ri, joriy platforma
uchun emas.

## Dalil (kod)

### 1. Bot buyruqlari — barchasi fayl-boshqaruv
`bot.py` handlerlari: `/start`, `/help`, `/myfiles`, `/folders`, `/newfolder`, `/web`, `/login`, `/logout_all`,
`/file <id>`, `/deletefolder` + fayl yuklash + callback'lar. **Katalog-browse yo'q**: raqamli-kod bo'yicha film
topish, qidiruv, film/serial ko'rish handeri YO'Q. Domen — `User`/`Folder`/`File`/`WatchProgress` (shaxsiy kutubxona).

### 2. Platforma core katalogini chaqirmaydi
`platform/backend/app` → core importlari faqat identity/resume seam'lari:
- `core_identity.py` → `core.db.models.user` (telegram_id identity mirror, #1)
- `core_store.py` → `core.db.models.Base` (alohida store, #1)
- `core_resume.py` → `core.db.models.library.ResumePosition` (**dead**, ADR-005 bo'yicha deferred)

`MediaContent` / `media_queries` (find/watch katalog) — **hech qayerda chaqirilmaydi**.

### 3. Ikki xil "kontent" domeni
- **Shaxsiy kutubxona** (platforma): foydalanuvchi yuklagan `File`lar (Folder/File/WatchProgress). Bot + webapp shuni boshqaradi.
- **Ommaviy katalog** (core, legacy'dan): `MediaContent`/`Movie`/`Series`/`Episode`/`MediaFile` — find/watch by numeric-code.
  Platformada faqat yengil `PublicTitle` (tezkino_id → kanal xabari) mavjud (`public_titles.py`), boy katalog emas.

## Nega bu blocker
Sprint 2.0 (goal #2) va Sprint 2.1 (goal #3) — "bot/fastapi → core". Lekin core katalogi bilan platforma boti
o'rtasida **integratsiya nuqtasi yo'q** (turli domenlar). Qaysi yo'nalish to'g'ri ekani — mahsulot qarori:

- Core katalogi kelajakda platformaga ulanadimi (platforma katalog-browse qo'shadimi)?
- Yoki core katalogi boshqa yuza (legacy/alohida bot) uchunmi, platforma esa faqat File Manager bo'lib qoladimi?
- "bot → core" aslida **`tezkino-legacy` boti**ni nazarda tutganmidi (u holda migratsiya legacy'da bo'ladi, platformada emas)?

Bu javob Sprint 2.0/2.1 ning butun mazmunini belgilaydi — shuning uchun kod yozishdan oldin Product Owner tasdiqi kerak.

## Ta'sirlanmagan ish (blockersiz davom etardi)
- Core: DB-agnostic, tested, migration round-trip — yashil. ✅
- Reconciliation seam'lar (#1 identity, #3 auth_session) — o'rnatilgan, tested. ✅
- H4 (platform alembic) — **qisman shu qarorga bog'liq** (agar platforma sxemasi katalogni qamrab kengaysa, baseline erta bo'ladi).

## Tavsiya (Chief Architect)
Platformani **File Manager** sifatida saqlab, core katalogini **alohida domen/yuza** deb hujjatlash (ADR).
"bot → core" migratsiyasini **legacy katalog boti** kontekstiga ko'chirish yoki katalog-browse'ni platformaga qo'shishni
**alohida yangi epic** sifatida rejalashtirish. Ammo bu — Product Owner qarori.
