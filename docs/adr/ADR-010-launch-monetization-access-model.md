# ADR-010: Launch monetizatsiya + access modeli — Hybrid (kanal-gate + Premium + pay-per-film)

**Sana:** 2026-07-17 · **Holat:** Accepted

> `BUSINESS.md §18.2/18.3/18.4` (va konsekvent §18.1) ochiq qarorlarini **hal qiladi**. ADR-003 entitlement
> seam'ini (API-layer) **konkretlashtiradi** — supersede qilmaydi. Qaror `/product-council` skill (b9a5ff1)
> orqali 6-linzali kengashdan o'tdi; Product Owner 2026-07-17'da `AskUserQuestion` bilan tanladi.

## Kontekst
`BUSINESS.md §18` monetizatsiya modelini, birlamchi access-gate'ni va Premium rolini Product Owner qaroriga
qoldirdi — bular qolgan hamma biznes-oqimni (promo, to'lov, subscription, analytics) ochadi/yopadi. Kengash
keystone qarorni ikki o'qqa ajratdi va har birini olti linzadan (Product · Growth · Finance · Security/Fraud ·
Architecture · Risk/Legal) o'tkazdi:

- **Monetizatsiya modeli:** Hybrid · Kanal+reklama · Pay-per-film · Premium-only.
- **Birlamchi access-gate (bepul tier):** kanal-a'zolik + kod · faqat kanal-a'zolik · faqat promo kod.

Asosiy tension ochiq qo'yildi: **Growth** eng past friksiyani (faqat kanal-a'zolik, kodsiz) xohlaydi;
**Finance** darrov daromadni (pay-per-film) xohlaydi. Trade-off — PO qarori. O'zbek bozori konteksti (bepul
kirish auditoriya quradi — bu `BUSINESS.md §1` bo'yicha aktivning o'zi) qarorga kirdi.

## Qaror
**1 — Monetizatsiya = Hybrid.** Bepul kirish kanal-a'zolik orqali (auditoriya = aktiv); **Premium** (oylik obuna)
friksiyani olib tashlaydi (recurring LTV); tanlangan eksklyuziv filmlar **pay-per-film**. **Reklama —
kechiktiriladi** (auditoriya yetguncha; alohida sotuv operatsiyasi bo'lgani uchun MVP'dan tashqarida).

**2 — Birlamchi access-gate (bepul tier) = kanal-a'zolik + promo kod.**
- **Promo kod** (reel'dan, masalan `38124`) = discovery + **attribution** + filmga yo'naltirish (bir martalik).
- **Kanal-a'zolik** = tomosha darvozasi, **davriy tekshiruv** (bir marta emas — bir marta a'zo bo'lib chiqib
  ketish abuse'ini yopadi). *Eslatma:* bu `§18.3`ning eski "bir marta tekshirish" tavsiyasini yangilaydi —
  PO davriy tekshiruvni tanladi.
- **Premium** foydalanuvchi barcha gate'larni bypass qiladi. **Pay-per-film** = alohida to'lov-gate.

**3 — Arxitektura (ADR-003 bilan izchil).** Barcha gate `EntitlementService` (platform API-layer)da
kompozitsiya qilinadi: `API → EntitlementService(gates) → core`. `core` payment/channel/subscription bilmaydi —
**payment-agnostic** qoladi. Gate'lar pluggable: `ChannelMembershipGate`, `PromoAttribution`, `PremiumBypass`,
`PayPerFilmGate` — har biri config bilan boshqariladi.

**4 — Konsekvent qaror (`§18.1`, attribution modelining natijasi).** Promo kod alohida **`PromoCode` domeni**
sifatida modellashtiriladi (mavjud `numeric_id`ni qayta ishlatish EMAS): attribution + kampaniya + muddat +
per-kod analytics kod-metadatasini talab qiladi. Bu texnik/qaytariladigan implementatsiya qarori — tanlangan
attribution modelidan bevosita kelib chiqadi.

## Oqibatlar
**(+)** Funnel har segmentga mos (bepul reel-tomoshabin → kanal-a'zo → Premium/pay-per-film); darrov (kanal
auditoriya + pay-per-film) va uzoq (Premium LTV) daromad; ADR-003 seam'i real bo'ladi; **two-way door** —
modelni keyin sozlash mumkin (faqat entitlement seam'i kengayadi).

**(+) Ochiladi — QURISH mumkin (yangi mahsulot xatti-harakati EMAS; tasdiqlangan modelni implementatsiya):**
`EntitlementService` seam + gate-kompozitsiya · `ChannelMembershipGate` (davriy) · `PromoCode` domeni +
redemption/attribution · funnel analytics event'lari. Payment-agnostic bo'lgani uchun paid branch'lardan
mustaqil quriladi.

**(−)** Eng ko'p qurilma (3 gate + entitlement kompozitsiya); murakkabroq analytics.

**(−) OCHIQ — keyingi kengash qarorlari (paid branch'larni bloklaydi, bepul funnel'ni EMAS):**
- **`§18.7`** To'lov provayderi (Payme / Click / Telegram Stars) — pay-per-film + Premium billing uchun.
- **`§18.4`** Premium aniq bundle (nima ochiladi) + narx.
- Kanal-gate: qaysi kanal(lar) (deploy config) + u barcha bepul filmga tegishlimi.

**Supersede:** yo'q. ADR-003 (`EntitlementService` = API-layer, `core` payment-agnostic) invariantini
konkretlashtiradi; `§18.3` ichidagi "bir marta tekshirish" tavsiyasini "davriy tekshiruv"ga yangilaydi.
