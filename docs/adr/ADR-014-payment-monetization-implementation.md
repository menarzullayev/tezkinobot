# ADR-014: To'lov + monetizatsiya implementatsiyasi (EP-3)

**Sana:** 2026-07-18 · **Holat:** Accepted · **Qaror qiluvchi:** PO (`/product-council` gate orqali)

Bog'liq: [ADR-010](./ADR-010-launch-monetization-access-model.md) (Hybrid monetizatsiya — qabul qilingan), [ADR-011](./ADR-011-entitlement-service-per-title-access.md) (per-title entitlement + gate stub'lari), [ADR-003](./ADR-003-core-design-decisions.md) (core payment-agnostik). BUSINESS.md §18.2/§18.4/§18.7/§18.8'ni yakunlaydi.

## Kontekst

Tezkino'da entitlement gate bor (`entitlement.py`: `AccessPolicy` FREE_PUBLIC/CHANNEL_GATED/PREMIUM/PAY_PER_FILM, `PremiumGate`/`PayPerFilmGate` — hozir shunchaki `deny()` stub'lari) + HMAC play ticket + promo-kod. Lekin **checkout yo'q** → pul oqimi ishlamaydi. EP-3 shu bo'shliqni yopadi.

`/product-council` (2026-07-18) 6 linzali kengash o'tkazdi: Product/Growth/Finance/Risk (inline) + **Security & Fraud** va **Architecture** (mustaqil agent linzalari). Bozor: O'zbekiston, Telegram-native, ko'p foydalanuvchida xalqaro karta yo'q (Payme/Click ustun).

**Ko'rib chiqilgan variantlar (model):** A. Hybrid · B. Faqat PPV · C. Obuna-first (SVOD) · D. AVOD. **Provayder:** Stars-first / karta-first / ikkalasi parallel. **Referral:** yo'q / kontent-krediti / naqd.

**Linzalar xulosasi:**
- **Architecture:** entitlement seam ALLAQACHON mavjud + toza — EP-3 backend = deny-stub gate'larga o'qish uchun `EntitlementGrant` berish. Core tegilmaydi (ADR-003). PPV + Premium = bitta `EntitlementGrant` jadval (`expires_at` nullable) → PPV avval, obuna keyin, re-model'siz. Provayderlar `PaymentProvider` interfeysi ortida (two-way door).
- **Security:** provayder webhook (imzo + summa + known-order + idempotency), Stars trust (`successful_payment` faqat autentifikatsiyalangan Bot API'dan), grant faqat server webhook yo'lida yoziladi (mijoz "men to'ladim" endpoint'i BO'LMAYDI). **VETO:** naqd/withdrawable referral mukofoti. **Prerequisite:** PPV'dan oldin ticket'ni viewer'ga bog'lash (`sign_play` + `telegram_id`).

## Qaror

**PO qarori (2026-07-18):**

1. **Model: HYBRID** — bepul channel-gated katalog (o'sish funneli saqlanadi) + **PPV** (pay-per-film, premyera/premium filmlar) + **ixtiyoriy Premium obuna**. Yangi mahsulot xatti-harakati emas — mavjud 4 `AccessPolicy` + ADR-010'ga checkout ulanadi.
2. **Provayder: UCHALASI PARALLEL** — Telegram **Stars** (mobil Mini-App digital-goods uchun yagona Apple/Google-mos, ~30% ushlanma) + **Payme** + **Click** (karta, Uzcard/Humo, ~2-3%). Eng keng qamrov.
3. **Referral: KONTENT-KREDITI (naqd EMAS)** — faqat to'lovli konversiyada mukofot (bepul kun/PPV krediti), clawback + har-referrer limit bilan. Naqd mukofot xavfsizlik tomonidan VETO qilingan.

**Implementatsiya (backend, platform-layer — core payment-agnostik qoladi):**
- **Data model** (platform store, ADR-004): `Transaction` (o'zgarmas ledger: provider/provider_ref UNIQUE = idempotency), `EntitlementGrant` (gate O'QIYDIGAN yagona manba: user_ref + scope['film'|'premium'] + content_id + `expires_at` nullable + source_transaction_id), ixtiyoriy `Subscription`.
- **Gate wiring:** `PayPerFilmGate`/`PremiumGate` deny-stub'lari `EntitlementGrant`'ni evaluate-paytida o'qiydi (JWT flag EMAS — clawback/expiry uchun jonli o'qish). `ViewerIdentity.is_premium` mijozdan HECH QACHON to'ldirilmaydi.
- **Provider abstraction:** `PaymentProvider` protokol (`create_invoice` + `parse_callback`) + umumiy `apply_paid_transaction → EntitlementGrant` (provider-blind, idempotent — promo.py naqshi). Registry `dict[str, provider]` (two-way door).
- **Build order:** (1) viewer-bound ticket (xavfsizlik prerequisite) → (2) `EntitlementGrant` + gate wiring → (3) Stars adapter (webhook infra yo'q, eng tez) → (4) Payme/Click webhook adapterlar → (5) referral content-credit.
- **Narх:** config-driven (`amount_minor` har tranzaksiyada saqlanadi) — PO xohlagan paytda o'zgartiradi (two-way door). So'mda, PPP.

**Xavfsizlik shartlari (majburiy):** ticket viewer'ga bog'lanadi · grant faqat autentifikatsiyalangan webhook/`successful_payment`'dan · webhook: imzo+summa+known-pending-order+idempotency · promo hech qachon pullik kontentni bepul ochmaydi + redemption rate-limit · subscription uchun per-viewer concurrent-stream cap · referral: paid-conversion-only + clawback + cap.

## Oqibatlar

**(+)**
- Pul oqimi ishlaydi; Hybrid free funnel'ni (o'sish) saqlaydi + premyera/power-user'ni monetizatsiya qiladi.
- Core tegilmaydi (ADR-003); mavjud gate seam qayta ishlatiladi — kichik, izchil o'zgarish.
- `expires_at` nullable → PPV va obuna bitta jadval; model o'zgarishi soft two-way door.
- Uchala provayder = maksimal qamrov + xalqaro-kartasiz muammo Stars bilan chetlanadi.
- Viewer-bound ticket ticket-sharing teshigini yopadi (barcha tier uchun foyda).

**(−)**
- Uch provayder = uch integratsiya + ko'proq webhook xavfsizlik ishi (har biri pre-ship security review).
- Stars ~30% ushlanma (mobil'da muqarrar).
- Referral content-credit eng ko'p anti-abuse mantiq talab qiladi — checkout MVP'dan KEYIN.
- Jonli provayder (Payme/Click merchant + Stars) real credential talab qiladi (bot token kabi PO gate).

**Supersedes/refines:** ADR-010 §18.7 (provayder) + §18.4 (premium) + §18.2 (model) + §18.8 (referral) — bu qarorlar shu ADR bilan yakunlanadi.
