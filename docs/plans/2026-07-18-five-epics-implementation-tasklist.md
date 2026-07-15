# Tezkino — 5 Strategik Funksiya: Implementatsiya Task-List

**Sana:** 2026-07-18 · **Manba:** [web-feature-gap-analysis.md](../research/2026-07-18-web-feature-gap-analysis.md)
**Maqsad:** 5 ta strategik bo'shliqni **to'liq** implement qilish. Har band `- [ ]` — bajarilgach belgilanadi.

## Umumiy qoidalar
- Har task pipeline'dan o'tadi: implement → test → mustaqil review → DoD (`docs/process/definition-of-done.md`).
- Business logic `core/`da (aiogram/FastAPI'dan mustaqil). API DB'ga query qatlami orqali tegadi.
- 💰 belgili har narsa `/product-council` PO gate'idan o'tadi (narх/provayder/trial/reklama).
- Egalar (agent-matrix): **streaming** (ticket/HMAC/Range/HLS), **backend** (core/query/schema/API), **frontend** (cinema SPA), **telegram** (bot/miniapp/initData), **security** (auth/imzo/to'lov), **devops** (transkod/CDN/deploy), **integration**/**reviewer** (modullararo).

## Bog'liqlik grafi (sequencing)
```
Epic 5 (Mini-App native) ─┬─> Epic 3 (Stars UI qismi)
Epic 2 (server state) ────┴─> Epic 4 (subscription/notif targeting)
Epic 1 (quality selector) ── mustaqil (tez)
Epic 3 (payment) ── AVVAL /product-council gate → keyin implement
```
**Tavsiya tartib:** Epic 1 (quality) → Epic 2 (server state) → Epic 5 (native) → Epic 4 (notif) → Epic 3 (payment, gate'dan keyin).

---

# Epic 1 — Adaptiv oqim (ABR/HLS) + sifat tanlash

**Nega:** past-tezlikli mobil tarmoqda watch-completion #1 drayveri. **Manbada 480/720/1080 bor** — faqat bittasi ishlatiladi.
**Hozir:** `PublicTitle.stream_url` = BITTA URL; `public_stream.play_title` proxy→302 redirect; ingest bitta sifat tanlaydi (`pick_stream`).
**Yondashuv:** **Faza 1 (tez g'alaba)** — mavjud 3 sifatni tanlanadigan qilish. **Faza 2 (katta)** — haqiqiy ABR/HLS transkodlash.

## Faza 1 — Multi-quality selector (data mavjud) — `streaming`+`backend`+`frontend`
### Data / model
- [ ] `PublicTitle`ga `stream_variants` (JSON: `{"1080p": url, "720p": url, "480p": url}`) ustuni + dialect-safe migratsiya (`platform/backend/app/models.py`).
- [ ] `scripts/ingest_asilmedia.py`: `pick_stream` o'rniga BARCHA http(s) sifatlarni `stream_variants`ga yozish (`stream_url` backward-compat uchun eng yuqori sifat qoladi).
- [ ] Bir martalik backfill: mavjud 9,276 `PublicTitle`ga `stream_variants`ni to'ldirish (`enrich_genres.py`ga `variants` mode yoki alohida skript, genrelarga tegmasdan).
### Backend (ticket + play)
- [ ] `POST /v1/ticket`: ixtiyoriy `quality` param qabul qilish; `sign_play`ga `quality`ni kiritish (HMAC tamper-himoya) — `public_stream.create_ticket` + `hmac_sign.py`.
- [ ] `GET /v1/play`: `quality` bo'yicha `stream_variants`dan variantni tanlash; yo'q bo'lsa eng yaqin past sifatga fallback; hech biri yo'q bo'lsa `stream_url` (`public_stream.play_title`).
- [ ] `/api/catalog/{id}` DTO: mavjud sifatlar ro'yxatini oshkor qilish (`available_qualities: ["1080p","720p","480p"]`) — watch handle emas, faqat labellar (xavfsiz).
### Frontend (player)
- [ ] `WatchPlayer`: sifat tanlash menyusi (Auto / 1080p / 720p / 480p) + "Data-saver" rejimi; tanlangan sifat ticket so'roviga uzatiladi.
- [ ] Sifat tanlovini `localStorage`'da (yoki server-pref, Epic 2) saqlash; default = data-saver (720p yoki avto).
- [ ] `.qtabs/.qtab` handoff dizaynidagi sifat tab'lari bilan bog'lash (Stage 2'da stub qilingan edi).
### Test / DoD
- [ ] Backend: ticket→play `quality` round-trip; fallback; imzo `quality`siz eskilarga mos (SQLite+PG).
- [ ] Frontend: sifat almashuvi player'ni qayta yuklaydi; pref saqlanadi.
- [ ] E2E: 3 sifatning har biri 206 video qaytaradi.
- **Acceptance:** foydalanuvchi 480/720/1080 orasida tanlaydi, tanlov saqlanadi, past tarmoqda 480p ishlaydi.

## Faza 2 — Haqiqiy ABR/HLS (transkodlash) — `devops`+`streaming` — 💡 katta, keyinroq
- [ ] Transkod pipeline: manbadan HLS renditions (240/360/480/720/1080p, ~400kbps past-rung) — ffmpeg, background worker (`workers.py`).
- [ ] Segment/pleylist saqlash + CDN (Cloudflare) + qisqa muddatli signed segment tokenlari.
- [ ] Master `.m3u8` generatsiya + `PublicTitle` da HLS manzili.
- [ ] Frontend: `hls.js` player (native HLS'siz brauzerlar uchun), avto-bitrate.
- [ ] QoE telemetriya (startup/rebuffer/error) — Epic bilan bog'liq analytics.
- **Eslatma:** proxy manbalar (AsilMedia) uchun transkod huquqi/cost'i tekshirilsin; Telegram-saqlangan fayllar uchun ustuvor. `/product-council` emas, lekin infra-cost qarori.

---

# Epic 2 — Server-side foydalanuvchi holati (favorites + continue, cross-device)

**Nega:** favorites/continue hozir faqat client-side → qurilmalararo yo'qoladi. Telegram-native ko'p-yuzali mahsulot uchun asosiy kamchilik.
**Hozir:** core'da `Favorite` + `ResumePosition` MODELLARI bor (`core/db/models/library.py`, `user_telegram_id` kalit); `core_resume.py`da `get_resume`/`upsert_resume` wrapper bor. **Yo'q:** core query qatlami (favorites), platform API endpointlari, web ulanishi.
**Muhim cheklov:** server holati **tasdiqlangan identity** talab qiladi (Mini-App `initData` → `telegram_id`, yoki web-login). Oddiy anonim brauzer → client-side qoladi yoki login so'raydi.

## Core (query qatlami) — `backend`
- [ ] `core/db/queries/library_queries.py`: `add_favorite`, `remove_favorite`, `list_favorites(user_telegram_id)`; `get_resume`, `upsert_resume`, `list_resume(user_telegram_id)` (agar resume core'da bo'lmasa ko'chir). Audit-decoupled, aiogram'siz.
- [ ] Core testlari: favorite add/remove/list idempotent; resume upsert; metadata-gate/import-purity buzilmaydi.

## Backend (platform API, authed) — `backend`+`security`
- [ ] `GET/POST/DELETE /api/me/favorites` — `X-Telegram-Init-Data` orqali `verify_init_data` → `telegram_id`; anonim → 401 (frontend client-side'ga tushadi).
- [ ] `GET /api/me/resume` (ro'yxat) + `PUT /api/me/resume/{content_id}` (position) — xuddi shu auth.
- [ ] Identity helper: `webapp_auth.verify_init_data`ni reuse qilib bitta `require_viewer` dependency (`platform/backend/app`), FREE catalog GET'larga tegmaydi.
- [ ] Rate-limit + validatsiya (position ≥0, content mavjud).

## Frontend (sinxronizatsiya) — `frontend`
- [ ] `lib/identity.ts`: Mini-App context'da `initData` bor-yo'qligini aniqlash (`telegram.ts` allaqachon bor).
- [ ] `lib/favorites.ts` + `lib/resume.ts`: identity BOR bo'lsa server (API hooks) + localStorage merge; YO'Q bo'lsa hozirgi client-only. Konflikt: `updatedAt` bo'yicha newest-wins merge.
- [ ] Birinchi authed yuklashda localStorage → serverга bir martalik migratsiya (merge), keyin server manba.
- [ ] Player `onProgress` → authed bo'lsa `PUT /api/me/resume` (throttled), aks holda localStorage (hozirgidek).

## Cross-surface — `telegram`+`integration`
- [ ] Bot / Mini-App / web bir xil `telegram_id` holatini o'qiydi (favorites/continue izchil).
- [ ] Integration test: Mini-App'da fav qo'shildi → web'da (authed) ko'rinadi.
- **Acceptance:** authed foydalanuvchi bir qurilmada continue qiladi → boshqasida davom etadi; anonim brauzer ishlashda davom etadi (client-side).

---

# Epic 3 — To'lov + monetizatsiya 💰

**Nega:** entitlement gate bor, checkout yo'q → pul oqimi ishlamaydi.
**Hozir:** `entitlement.py` (AccessPolicy, Gate, Decision, RequiredAction) + `promo.py` bor. **Yo'q:** to'lov provayderi, tranzaksiya modeli, checkout, Stars.

## ⛔ AVVAL: `/product-council` PO gate (implement'dan oldin)
- [ ] `/product-council` kengashi (6 linza) → trade-off matritsa → `AskUserQuestion` → **PO qaror** → ADR. Qarorlar:
  - [ ] To'lov provayderi: **Payme** va/yoki **Click** (Uzcard/Humo qamrovi).
  - [ ] Model: obuna (SVOD tier'lari?) · PPV (PAY_PER_FILM narх?) · trial (kun?) · reklama (AVOD?).
  - [ ] Narх (so'mda, PPP) + yillik chegirma.
  - [ ] Telegram Stars: PPV va/yoki obuna.
  - [ ] Referral rewards siyosati.
- [ ] ADR yozilgach — quyidagi implement bandlari ochiladi.

## Data / model — `backend`
- [ ] `Transaction` + `Subscription` (yoki `Entitlement grant`) modellari: user, tur (subscription/ppv/promo), provider, status, muddat, summa, idempotency key.
- [ ] Migratsiya + core/platform store chegarasi (to'lov = platform-layer, core payment-agnostic qoladi — ADR-003).

## To'lov integratsiyasi — `backend`+`security`+`devops`
- [ ] **Payme/Click** merchant API: invoice yaratish, webhook (to'lov tasdiqlash), imzo/HMAC tekshirish, idempotent grant.
- [ ] **Telegram Stars**: `sendInvoice`/`openInvoice` + `pre_checkout_query` + `successful_payment` handler (`bot.py`), XTR bilan entitlement grant.
- [ ] To'lov muvaffaqiyatida entitlement berish (subscription muddati / PPV unlock) — `entitlement` gate shu grantni o'qiydi.
- [ ] Auto-renewal + dunning (failed payment retry + bildirishnoma — Epic 4).
- [ ] Security review: webhook autentifikatsiya, replay-himoya, narх tampering, grant idempotentligi.

## Frontend / Mini-App — `frontend`+`telegram`
- [ ] Paywall/checkout UI: gate `required_action` (premium_required/purchase_required) → to'lov ekrani.
- [ ] Upsell prompt (paywall momentida: "HD'da och" / "Premium"), narх ko'rsatish.
- [ ] Stars invoice UI (Mini-App'da, Epic 5 bilan).
- [ ] Kvitansiya / muvaffaqiyat holati + entitlement yangilanishi.
- **Acceptance:** foydalanuvchi PPV filmni Payme/Click yoki Stars bilan sotib oladi → darhol tomosha qiladi; obuna avtomatik yangilanadi.

---

# Epic 4 — Retention / bildirishnoma dvigateli

**Nega:** yangi film/epizod/continue eslatmalari yo'q. Bot (bepul, yuqori-ochilish) bor, trigger/broadcast yo'q — eng arzon retention richagi.
**Hozir:** `bot.py` (aiogram, promo redemption + Mini-App button). **Yo'q:** subscription modeli, trigger, broadcast, prefs.

## Data / model — `backend`
- [ ] `NotificationSubscription` (user follows: new_content / followed_series / resume_reminder / promos) + per-kategoriya prefs.
- [ ] `NotificationLog` (yuborilgan, delivered, opened, click) — analytics + dedup + rate-limit.

## Trigger dvigateli — `backend`+`telegram`
- [ ] **New-content** eventi: yangi `MediaContent` publish → obunachilarga broadcast.
- [ ] **New-episode** eventi: followed seriaga yangi epizod → follower'larga.
- [ ] **Continue reminder**: N kun oldin boshlangan, tugallanmagan → nudge (scheduler/`workers.py`).
- [ ] **Expiry/dunning**: obuna/PPV muddati tugashi (Epic 3 bilan).
- [ ] Deep-link: har alert → aynan filmga/playbackka (`start=` yoki Mini-App startapp).

## Delivery + boshqaruv — `telegram`+`backend`
- [ ] Bot broadcast servisi: segmentli yuborish, rate-limit (Telegram limitlari), quiet-hours, retry.
- [ ] Per-user notification prefs (opt-in/opt-out kategoriya bo'yicha) — bot + Mini-App sozlamalar.
- [ ] In-app/in-bot notification inbox (bell — cinema'da stub bor).

## Admin — `backend`+`frontend(admin)`
- [ ] Broadcast/push konsoli: segment tanlash, xabar, jadval, delivery-status tracking.

## Test / DoD
- [ ] Trigger→delivery round-trip; prefs opt-out hurmat qilinadi; rate-limit; deep-link ochiladi.
- **Acceptance:** yangi film qo'shilganda obunachilar TG'da xabar oladi + bosib to'g'ridan filmга tushadi; continue eslatmasi ishlaydi.

---

# Epic 5 — Telegram Mini-App native tajriba

**Nega:** hozir "webview" his qilinadi. `themeParams`/MainButton/haptics/fullscreen/CloudStorage/Stars yo'q → "native" emas.
**Hozir:** `webapp_auth` (`initData` HMAC) + `lib/telegram.ts` (initData olish) bor. **Yo'q:** WebApp SDK'ning aksar native imkoniyatlari.

## Frontend WebApp SDK integratsiyasi — `frontend`+`telegram`
- [ ] `lib/telegram.ts`ni kengaytirish: `WebApp.ready()`, context detektsiyasi (Mini-App vs oddiy brauzer — grace).
- [ ] **themeParams → CSS**: Telegram bg/accent/button/section ranglarini CSS o'zgaruvchilarga bog'lash (Day/Night/custom) — dizayn tokenlari bilan uyg'un.
- [ ] **MainButton**: har ekranda 1 asosiy amal (Tomosha / Och / Obuna / Kod ol) + loading holati.
- [ ] **BackButton**: Mini-App back → in-app navigatsiya; playback/checkout paytida `closingConfirmation`.
- [ ] **HapticFeedback**: play/unlock/favorite/error'da (light/success/error).
- [ ] **requestFullscreen/exitFullscreen** (Mini-App 2.0): player'da immersiv kino viewport.
- [ ] **CloudStorage** (yoki server, Epic 2): continue/favorites sync alternativasi.
- [ ] Inline mode + share sheet: poster+deep-link kartasini istalgan chatga (virallik).
- [ ] (P3) `addToHomeScreen`, `lockOrientation` (playback landscape).

## Backend / Bot — `telegram`
- [ ] Stars invoice oqimi (Epic 3 bilan): `sendInvoice`/`openInvoice`.
- [ ] Inline query handler (`bot.py`): title qidiruv → poster+deep-link natija.

## Test / DoD
- [ ] Telegram ichida sinov (theme moslashuvi, MainButton, haptics, fullscreen, back).
- [ ] Oddiy brauzerda regresiya yo'q (SDK yo'q bo'lganda graceful).
- **Acceptance:** Mini-App'da ochilganda Telegram temasiga moslashadi, MainButton/haptics/fullscreen ishlaydi, "native" his qilinadi.

---

## Umumiy DoD (har epic yakunida)
- [ ] `core` gate'lar: `pytest core/tests -q` · `ruff check core/` · `mypy core/`.
- [ ] `platform` testlar: `pytest platform/backend/tests -q`; cinema `npm run build` yashil.
- [ ] Migratsiya round-trip (SQLite + Postgres CI).
- [ ] Mustaqil review (reviewer agent) + security review (auth/to'lov/imzo tegilsa).
- [ ] Integration agent: modullararo kontrakt buzilmagan.
- [ ] Har o'zgarish screenshot/e2e bilan tasdiqlanadi (mumkin bo'lganda).
- [ ] ADR yangilanadi (arxitektura/biznes qaror bo'lsa).

*Reja manbasi: gap-analysis (201 funksiya) + kod bazasi inventarizatsiyasi, 2026-07-18. Har band boshlashdan oldin egasi (agent) tayinlanadi.*
