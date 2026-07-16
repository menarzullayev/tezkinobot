# ADR-006: Platform target architecture — modular platform over shared `core` domain

**Sana:** 2026-07-17 · **Holat:** Accepted · **Manba:** Product Owner qarori (Sprint 2.0 direction) · **Bog'liq:** ADR-001/002/003/004, [sprint-2.0-scope-finding.md](../architecture/sprint-2.0-scope-finding.md)

## Kontekst
Sprint 2.0 scope finding'da aniqlandi: joriy `platform/backend` boti — shaxsiy File Manager, core `MediaContent`
katalogini ishlatmaydi. "bot → core find/watch" premisi noaniq edi. Product Owner yo'nalishni hal qildi:

> **Joriy platforma — asosiy Tezkino platformasiga aylanadi. File Manager mahsulot EMAS — u platformaning bitta moduli.**

Maqsad-arxitektura:
```
Platform
 ├── Catalog        (film/serial/anime — core MediaContent find/watch ustida)
 ├── Streaming      (signed ticket, MTProto, Range/HLS)
 ├── Telegram Bot   (aiogram/Pyrogram delivery)
 ├── Mini App       (Telegram WebApp)
 ├── Web            (Vite SPA)
 ├── File Manager   (joriy Folder/File — endi bitta modul)
 ├── Admin          (kontent boshqaruvi)
 └── API            (FastAPI — modullar uchun transport)
```

Qoidalar (PO):
- **Legacy kodni ko'r-ko'rona ko'chirma** — faqat **qayta ishlatiladigan biznes-mantiqni ajrat**.
- **Yangi mahsulot xatti-harakatini** Product Owner tasdig'isiz kiritma.
- Kutish davomida ruxsat: infra, CI, test, security, DB-abstraksiya, hujjat, texnik-qarz.

## Qaror

### 1. Modulli monolit (microservice EMAS)
Bitta deployable platforma, ichida aniq chegarali modullar. Sabab: past coupling + past maintenance + YAGNI —
hozirgi ko'lamda microservice overhead'i asossiz. Modullar keyinchalik kerak bo'lsa ajratiladi (reversible).

### 2. `core/` = umumiy domen yadrosi, modullar = delivery
`core/` (ADR-001/002/003) transport-mustaqil biznes-mantiq bo'lib qoladi. Modullar core'ni **chaqiradi**, aksincha emas:
- **Catalog** moduli → core `MediaContent`/`Episode`/`MediaFile` find/watch query'lari (allaqachon ajratilgan — bu qaror uni **tasdiqlaydi**).
- **File Manager** moduli → joriy `Folder`/`File`/`WatchProgress` (delivery-specific; qayta ishlatiladigan qism chiqsa core'ga ko'chadi).
- Boshqa modullar → o'z delivery konsernida, umumiy mantiq core'da.

### 3. Extract-not-migrate
Legacy (`tezkino-legacy`) va joriy platforma kodidan **faqat qayta ishlatiladigan biznes-mantiq** core'ga ajratiladi
(ADR-002 boundary + audit-decoupling naqshi). To'g'ridan-to'g'ri ko'chirish (audit/aiogram bog'liqliklari bilan) yo'q.

### 4. Struktura inkremental yetiladi (hozir katta refactor YO'Q)
8-modulli papka strukturasi **darhol** yaratilmaydi (YAGNI — churn + erta abstraksiya xavfi). Har modul o'z ishi
boshlangtida chegarasi bilan ajraladi. Hozir: maqsad + prinsip hujjatlanadi; enabling infra (migration governance,
DB-abstraksiya, test) tayyorlanadi.

### 5. Governance
- **HOW** (Strangler, inkremental reconciliation) — ADR-004 kuchda qoladi.
- **TARGET** (bu modulli arxitektura) — shu ADR.
- Har yangi modul yoki mahsulot xatti-harakati — Product Owner tasdig'i + kerak bo'lsa alohida ADR/RFC.

## Oqibatlar
- (+) Core katalog ajratilishi **tasdiqlandi** — bekor ish emas; Catalog moduli uni iste'mol qiladi.
- (+) File Manager saqlanadi (bitta modul) — qayta yozilmaydi.
- (+) Aniq chegara: delivery (modul) vs domen (core) — past coupling, testlanadigan.
- (+) Reversible: modulli monolit keyin microservice'ga bo'linishi mumkin, aksincha qiyin.
- (−) Modul chegaralari intizom talab qiladi (drift audit har fazada — mavjud qoida).
- (−) "Platforma = mahsulot" degani platforma kodi endi ruff/type/test gate'lariga tortiladi (hozir legacy debt — L4).

## Keyingi (enabling infra — mahsulot xatti-harakatisiz)
- Platform **migration governance** (alembic; hozir faqat `create_all`) — H4.
- Platform **DB-abstraksiya** dialect-flexible (core naqshi bo'yicha).
- Platform **quality gate'lari** bosqichma-bosqich (ruff/type/test — L4).
- Har modul chegarasi kerak bo'lganda ADR bilan rasmiylashtiriladi.
