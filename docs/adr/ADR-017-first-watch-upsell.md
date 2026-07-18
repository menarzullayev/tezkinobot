# ADR-017: First-watch upsell (birinchi tomoshadan keyin 1 CTA)

**Sana:** 2026-07-18 · **Holat:** Accepted

## Kontekst

Foydalanuvchi birinchi filmni ko'rgan lahza — peak-intent (mahsulot yoqqan, e'tibor eng yuqori). Hozir bu
moment ishlatilmaydi. `/product-council` (2026-07-18) kengashi bu retention/monetization lever'ini ko'rib chiqdi.

Ko'rib chiqilgan CTA variantlari: A. faqat follow · **C. follow + soft premium eslatma** (PO TANLADI) · D. upsell
yo'q (toza tomosha).

Muhim topilmalar:
- **Architecture:** **yangi column KERAK EMAS** — `NotificationLog` unique `(user_telegram_id, dedup_key)`
  (`models.py:253`) once-ever marker sifatida ishlaydi: `first_watch_upsell:<tid>` birinchi kuzatilgan watch'da
  jo'natiladi, keyin abadiy skip. Durable `notification_jobs` queue + `_deliver` qayta ishlatiladi. Core'ga
  tegmaydi (ADR-003, metadata gate yashil). **S effort.**
- **Security/Privacy:** `first_watch_at` signali **views_count'dan DERIVE QILINMASIN** — u inflatable (per-viewer
  dedup yo'q, FREE_PUBLIC auth talab qilmaydi, `public_stream.py:198`). Autentifikatsiyalangan watch'ga
  (`verify_init_data` → telegram_id) bog'lansin. Maxfiylik: film nomini aytmasdan **umumiy matn** ("Yoqdimi?")
  — Telegram DM ko'pincha ko'rinadigan ekranда. **Opt-in category orqali** (`opted_in_recipients`), opt-out
  qilganlarga jo'natilmaydi.

## Qaror

**Birinchi tomoshadan keyin bitta CTA — follow + soft premium eslatma:**
- Trigger: `/v1/ticket`da autentifikatsiyalangan viewer birinchi marta kuzatilganda, `notification_jobs` queue'ga
  `first_watch_upsell` kind enqueue qilinadi (dedup-key `first_watch_upsell:<tid>` = once-ever marker; enqueue
  oldidan `already_sent` pre-check optimizatsiya sifatida).
- CTA matni: umumiy peak-intent ("Yoqdimi? Kanalga a'zo bo'ling" + Premium yumshoq eslatish) — film nomi
  aytilmaydi (maxfiylik). Uzbekcha, sentence-case, qisqa (i18n catalog).
- Opt-in: mavjud notification category orqali (promos/reminders), opt-out hurmat qilinadi.
- `first_watch_at`: dedup-key marker yetarli (V1). Agar keyin *timed* upsell yoki cohort analytics kerak bo'lsa —
  bitta nullable timestamp **alohida platform jadvalда** (`NotificationPref`/`TitleFollow` idiomi, telegram_id-keyed,
  core FK yo'q), `core.users`ga EMAS.

## Oqibatlar

**(+)** Peak-intent retention lever; notif kanalini ochadi (follow) + revenue signal (soft premium).
**(+)** 0 schema (dedup-key marker), core toza (ADR-003), durable queue qayta ishlatiladi. Two-way door.
**(−)** Signal autentifikatsiyalangan watch'ga bog'lanishi SHART (views_count inflatable) — implementatsiya talabi.
**(−)** Soft premium eslatma D3 (payments) live bo'lganда to'liq ma'no beradi; undangacha "tez orada" framing.
**(−)** Checkpoint-granular dedup (COMMIT_EVERY=25) — crash'da ≤24 takror-yuborish (kamdan-kam, qabul qilingan).
**Veto:** `first_watch_at` (yoki har qanday upsell/monetization state) `core.db.models`ga qo'yilmaydi (ADR-003).
**Bog'liq:** EP-4 notifications, ADR-017 yangi §18.12 sifatida BUSINESS.md'ga.
