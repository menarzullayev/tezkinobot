# ADR-020: Ikki qatlamli kontent xizmati — proxy = bepul, Telegram storage = pullik

**Sana:** 2026-07-20 · **Holat:** Accepted · **Manba:** Product Owner qarori (`/product-council`, Security + Architecture linzalari) · **Bog'liq:** ADR-010, ADR-011, ADR-012, ADR-013, ADR-018

## Kontekst

Katalogda **9276 title** bor, hammasi `source_type='proxy'`; saqlash kanalida **1 ta** telegram-manbali
film (`merlin-65`).

> **Tuzatish (kengash paytida qilingan xato, yozib qo'yiladi).** Dastlab "A1 ko'prik (ADR-012) ulanmagan,
> hech narsa `is_watchable` emas" deb hisoblangan edi va bu Architecture linzasi tomonidan ham takrorlandi.
> **Bu noto'g'ri.** Sabab: katalog **ro'yxat** endpointi `is_watchable` maydonini umuman qaytarmaydi (u faqat
> **detail** javobida bor), shuning uchun ro'yxatdan chiqarilgan xulosa dalil emas, artefakt edi. O'lchangan
> haqiqat: `public_titles` ↔ core `custom_code` **kesishmasi 9276/9277**, `stream_url` 9276 qatorda
> to'ldirilgan, va detail `is_watchable: true` + `watch_id` qaytaradi. **A1 ko'prik ULANGAN.**

Bugun tasdiqlangan (jonli o'lchov, taxmin emas):
- **Ikkala qatlam ham uchidan-uchiga ishlaydi.** Bepul (proxy): `/v1/ticket` → `/v1/play` → **302** crawled
  manbaga. Pullik (telegram storage): `/v1/ticket` → `/v1/play` → **206 Partial Content**, seek ham ishlaydi.
- Hozirgi taqsimot: **`free_public` × proxy → 9276**, **`free_public` × telegram → 1**. Ya'ni qatlamlash
  texnik jihatdan tayyor, lekin hali **qo'llanilmagan** — birorta title `CHANNEL_GATED`/`PREMIUM`/`PAY_PER_FILM` emas.
- Telegram storage oqimi **to'liq ishlaydi**: `/v1/ticket` → HMAC → `/v1/play` → `206 Partial Content`,
  `content-range` to'g'ri, 387 MB fayl, seek ham ishlaydi (MTProto pool shu kuni tuzatildi).
- **`source_type='proxy'` legacy Node servisi EMAS.** U allaqachon backend Python ichida
  ([`public_stream.py:331`](../../platform/backend/app/routers/public_stream.py)) — ticket gate'idan **keyin**
  302 redirect. Ya'ni "proxy'ni gate ortiga kiritish" bajarilgan ish.
- Legacy Node `stream-proxy/` — **ortiqcha dublikat**: bir xil `STREAM_SIGNING_SECRET` bilan **gate'siz**
  ticket mint qiladi (`stream-proxy/src/server.js:111-121`, `src/sign.js:3-5` tid-ko'r). Bu funksiya emas, qarz.
- `policy_allows_source` VETO'si kodda mavjud va fail-closed (`public_stream.py:315`).

**Ko'rib chiqilgan variantlar:**
- **A — Storage-first:** 9276 ni Telegram'ga ko'chirish. Xavfsizlik jihatidan eng toza, lekin ≈**7.2 TB**
  trafik, real **3–6 hafta**, **bir yo'nalishli eshik**, va ADR-013 notice-and-takedown'ni qiyinlashtiradi
  (endi DB flag emas, kanal xabarini ham o'chirish kerak).
- **B — Ikki qatlam:** proxy = bepul/kanal-gated, Telegram storage = pullik (curated subset).
- **C — Katalogni qisqartirish:** crawled 9276 ni tashlash. Litsenziya riski eng past, funnel eng zaif.

**Linzalar:** Security — `A > C > B >> "proxy'da gate"`; B qabul qilinadi, **2 shart bilan**.
Architecture — B, ichida C ni **ko'lam parametri** sifatida (top ~200–500 title ≈ 200 GB, 1–2 kun =
A ning ~95% qiymati ~5% narxida). **PO B ni tanladi** (2026-07-20).

## Qaror

**Ikki qatlamli xizmat.** Qatlam chegarasi = `source_type` × `access_policy` matritsasi (allaqachon mavjud):

| Qatlam | `source_type` | `access_policy` | Maqsad |
|---|---|---|---|
| **Bepul** | `proxy` | `FREE_PUBLIC` / `CHANNEL_GATED` | Katalog hajmi — funnel jozibasi |
| **Pullik** | `telegram` | `PREMIUM` / `PAY_PER_FILM` | Marja; curated ~200–500 top title |

**Pullik kontent hech qachon `proxy` manbadan xizmat qilinmaydi** (ADR-018 VETO kuchda; sabab: 302 redirect
foydalanuvchiga xom, autentifikatsiyasiz URL beradi — nusxalansa **bekor qilib bo'lmaydigan** kirish).

**Majburiy shartlar (qabul qilishning bir qismi):**
1. **Legacy Node `stream-proxy/` dekomissiya** (ADR-018 P2). Agar biror sababga ko'ra saqlansa —
   **alohida sekret** olishi shart; bir xil sekret bilan ikki qatlam aslida bitta qatlam.
2. **Qatlamlashni qo'llash** — hozir hamma narsa `free_public`. Bepul qatlamga `CHANNEL_GATED` (funnel
   gate'i yoqilganda), pullik qatlamga `PREMIUM`/`PAY_PER_FILM` + `telegram` manba beriladi.
   Registratsiya/policy-set chegarasida **validatsiya majburiy**, aks holda pullik×proxy kombinatsiyasi
   faqat play vaqtida 403 bilan ushlanadi (to'lagan mijoz uchun yomon UX).
3. **`custom_code` → `numeric_id` id-space** (ADR-018 SP2 REQUIRE#1) — **tekshirilsin**. Kengashda bu
   "nomuvofiq" deb aytilgan edi, lekin `tezkino_id`↔`custom_code` kesishmasi 9276/9277 chiqdi; da'vo
   o'lchanmagan, shuning uchun shart emas, **tekshiruv** vazifasi.

> A1 backfill **kerak emas** — ko'prik allaqachon ulangan (yuqoridagi tuzatishga qarang).

## Oqibatlar

- (+) Katalog **darhol** tirik bo'ladi (A1 backfill'dan keyin) — 3–6 haftalik muzlashsiz.
- (+) **Two-way door**: qatlam chegarasi ma'lumot (`source_type`/`access_policy`), kod emas — fikr o'zgarsa
  title'lar qatlamlar orasida ko'chadi.
- (+) ADR-010 (Hybrid), ADR-011 (per-title policy), ADR-013 (hybrid serving) bilan to'liq mos; yangi
  abstraksiya kerak emas.
- (+) Migratsiya **darajalanadi**: pullik qatlam ~200 GB, 1–2 kun — 7.2 TB emas.
- (−) Chegara **ma'lumot chegarasi**: noto'g'ri `access_policy` pullik titlni proxy qatoriga tushiradi.
  Kod buni fail-closed ushlaydi (403), lekin natija — to'lagan mijoz kontentni ko'rmaydi. Registratsiya/
  policy-set chegarasida validatsiya majburiy.
- (−) Bepul qatlam 302 redirect'da qoladi: URL nusxalanishi mumkin. Bu **qabul qilingan** — bepul kontent
  uchun ulashish yo'qotish emas; pullik kontent uchun VETO buni allaqachon bloklaydi.
- (−) Litsenziya yuzasi (B3) yopilmaydi — 9276 crawled title provenance masalasi ochiq qoladi; ADR-013
  notice-and-takedown qo'llanadi.

**To'ldiradi:** ADR-012 (A1 ko'prik nihoyat ulanadi) · ADR-013 (hybrid serving'ga aniq qatlam qoidasi beradi).
**Kuchda qoldiradi:** ADR-018 VETO (pullik ≠ proxy) va P1/P2 go-live blokerlari.
