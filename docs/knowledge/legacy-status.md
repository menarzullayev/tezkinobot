# `tezkino-legacy` — SUPERSEDED (reference-only)

**Sana:** 2026-07-17 · **Holat:** Superseded · **Manba:** tech-debt L3

`tezkino-legacy` (`/home/nsn/Telegram/tezkino-legacy` — sibling clone) — **build/deploy manbasi EMAS**. U faqat
**reference**: katalog find/watch biznes-mantiqining GOLD nusxasi (`app/core|db|config`), undan `core/` ajratilgan.

## Qoidalar
- **Manba deb ishlatilmaydi.** Go-forward mahsulot — modulli platforma (ADR-006) + `core/` domeni.
- **Ko'r-ko'rona ko'chirilmaydi.** Faqat qayta ishlatiladigan biznes-mantiq ADR-002 boundary + audit-decoupling
  naqshi bilan `core/`ga ajratiladi (extract-not-migrate). Legacy'ning audit/aiogram bog'liqliklari ko'chmaydi.
- **Sinxron emas.** Legacy `core/` bilan yangilanmaydi; farqlar kutilgan. Yangi ish `core/` + platformada.

## Nima uchun saqlanadi
Katalog xatti-harakatining (numeric-code find, polimorfik movie/series, FTS) tarixiy referensi — ajratish
to'g'riligini tekshirish uchun. Bog'liq: [[legacy-source-location]], ADR-001/002.
