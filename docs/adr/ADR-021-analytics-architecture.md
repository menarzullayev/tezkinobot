# ADR-021: Analytics arxitekturasi — tashqi mahsulot-analitikasi + to'liq ichki voqea jurnali

**Sana:** 2026-07-20 · **Holat:** Accepted · **Manba:** Product Owner qarori (`/product-council`, §18.6) · **Bog'liq:** ADR-003, ADR-010, ADR-011, ADR-020

## Kontekst

`BUSINESS.md §18.6` Sprint 2.0 dan beri ochiq turgan yagona o'lchov qarori edi. Bugungi holat (jonli
`/getme` ko'rsatkichlari, taxmin emas):

```
Voronka (24s): 0 yangi · 0 faol · 0 promo · 0 kod
Daromad:       0 · 0 to'lov · 0 faol ruxsat
```

Mahsulot qurilgan va ishlayapti (9276 title tomosha qilinadigan, ikkala oqim qatlami tasdiqlangan), lekin
**birorta voqea qayd etilmaydi**. Bu qolgan ochiq qarorlarni bloklaydi: §18.5 (film-ochilish UX), §18.10
(eksklyuziv oyna) va narx modeli (§18.4 qiymatlari) — uchalasi ham voronka raqamlariga tayanadi.

**Ko'rib chiqilgan variantlar:**
- **(a) Faqat ichki `AnalyticsEvent`** — maxfiylik to'liq o'zimizda, tashqi bog'liqlik yo'q; lekin dashboard,
  funnel vizualizatsiya va retention kohortlarini noldan qurish kerak.
- **(b) Tashqi (PostHog/Umami) + minimal ichki funnel** — tez, boshqaruv yuki past, dashboard tayyor.
  Kengash va CTO tavsiyasi shu edi.
- **(c) Ikkalasi to'liq** — maksimal ko'rinish + ma'lumot egaligi, eng qimmat.

**PO (c) ni tanladi** (2026-07-20), (b) tavsiya qilingan bo'lishiga qaramay. Sabab-kontekst: PO bir vaqtda
butun katalogni `CHANNEL_GATED` qilishni tanladi (quyida), ya'ni bepul/gated taqqoslash bazasi bo'lmaydi —
batafsil ichki jurnal shu ko'r nuqtani qisman qoplaydi.

## Qaror

**Ikki qatlamli o'lchov.**

1. **Tashqi mahsulot-analitikasi** — SPA tomonidagi voqealar (sahifa ko'rish, qidiruv, detail, play bosish,
   gate ko'rinishi, join bosish). Dashboard, funnel va retention shu yerdan o'qiladi.
2. **Ichki `AnalyticsEvent`** — server tomonidagi to'liq voqea jurnali (ticket mint, gate qarori va sababi,
   play boshlanishi, grant, promo redeem). Bu **ma'lumot manbai (source of truth)**; tashqi qatlam undan
   ustun emas.

**Arxitektura chegaralari (majburiy):**
- Voqea jurnali **API qatlamida** yashaydi (`platform/backend`), core'da EMAS. Core payment-agnostik va
  o'lchov-agnostik qoladi (ADR-003 D2 bilan bir xil mantiq).
- Tashqi provayderga **shaxsni aniqlovchi ma'lumot yuborilmaydi** — `telegram_id` xom holda emas, faqat
  barqaror anonim identifikator sifatida (hash). Xom `initData` hech qachon yuborilmaydi.
- Voqea yozish **hech qachon so'rovni bloklamaydi**: xato bo'lsa log'ga tushadi va oqim davom etadi
  (fail-soft), aynan `probe_storage_channel` naqshi kabi.
- SQLite hozirgi store (PO qarori: 10K foydalanuvchigacha). Voqea oqimi og'ir bo'lsa **retention siyosati**
  (masalan 90 kun) qo'llanadi — cheksiz o'smaydi.

## Oqibatlar

- (+) §18.5 / §18.10 / narx qarorlari nihoyat **dalilga** tayanadi.
- (+) Ikki manba bir-birini tekshiradi — tashqi qatlam yo'qolsa ham server jurnali qoladi.
- (−) Eng qimmat variant: ikkita tizim quriladi va saqlanadi. 0 foydalanuvchi bosqichida ortiqcha bo'lishi
  mumkin — PO buni bilgan holda tanladi.
- (−) Tashqi provayder = yangi maxfiylik yuzasi. Yuqoridagi anonimizatsiya cheklovi shuning uchun majburiy.
- (−) SQLite'da voqea jadvali o'sish nuqtasi bo'ladi; retention siyosatisiz bu 10K'gacha ham muammo.

## Bog'liq operatsion qaror — gate ko'lami

Xuddi shu kengashda PO **butun katalogni (9276 title) `CHANNEL_GATED`** qilishni tanladi
(`@tezkinotop`, id `-1004392657194`; bot 2026-07-17 dan admin). Bu ADR-010 (kanal-a'zolik = birlamchi bepul
gate) va ADR-020 (bepul qatlam = proxy manba) ning **qo'llanilishi** — yangi arxitektura qarori emas,
shuning uchun alohida ADR ochilmadi.

Rad etilgan muqobil: bepul namuna to'plami + qolgani gated (§18.5 "preview→gate" mantiqi). PO maksimal
o'sish bosimini tanladi. **Yozib qo'yilgan risk:** taqqoslash bazasi bo'lmaydi — gate bounce'ni oshirdimi
yoki yo'qmi, o'lchab bo'lmaydi. Bu ikki tomonlama eshik: `access_policy` — ma'lumot, kod emas.
