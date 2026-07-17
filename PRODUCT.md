# Tezkino — Product Vision

**Nima:** O'zbek tilida tarjima kinoteatr — filmlar, seriallar, anime, multfilmlar. Web SPA + Telegram bot + Mini App + TV.

**Kim uchun:** o'zbek tomoshabin — tez film topib, darhol tomosha qilmoqchi (poster bo'yicha skan, 3 soniyada kategoriya→film→play).

**Jobs To Be Done (JTBD):**
- Filmni tez topish (qidiruv / janr / yil / numeric-kod).
- Darhol tomosha (o'zbek dublyaj, 480p–4K, reklamasiz).
- Davom ettirish (resume), sevimlilar, yuklab olish.

**Dizayn tili:** iliq parchment (`#f5f4ed`) + terracotta aksent (`#c96442`), Newsreader serif sarlavha + Manrope UI (`docs/design/`).

**Manba:** AsilMedia katalogi + Telegram Storage; real hamkorlik filmi "Kalaxari tuzog'i".

## Platforma (modullar) — go-forward
Joriy platforma **asosiy Tezkino platformasi**ga aylanadi (PO qarori, 2026-07-17). File Manager — mahsulot emas,
**bitta modul**. Maqsad-arxitektura (modulli monolit, umumiy `core/` domeni ustida — batafsil: [ADR-006](docs/adr/ADR-006-platform-target-architecture.md)):

`Catalog · Streaming · Telegram Bot · Mini App · Web · File Manager · Admin · API`

Prinsip: legacy'ni ko'r-ko'rona ko'chirmaymiz — **faqat qayta ishlatiladigan biznes-mantiqni** `core/`ga ajratamiz;
yangi mahsulot xatti-harakati PO tasdig'i bilan.

## Biznes arxitekturasi
Marketing → Promo Code → Access → Monetization oqimi va monetizatsiya/analytics/promo-kod/access-policy qarorlari:
**[BUSINESS.md](BUSINESS.md)** (biznes arxitekturasini muzlatish; §18 — Product Owner qarorlari kutilmoqda).

**Agentlar uchun:** har qaror shu JTBD'ga + biznes funnelга (BUSINESS.md) xizmat qilishi kerak — texnik to'g'rilik yetarli emas.
