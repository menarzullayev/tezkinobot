# Tezkino — Pattern-Transfer tavsiyalari (~/Telegram loyihalar analizi)

**Sana:** 2026-07-18 · **Manba:** 8 sibling Telegram loyiha (tgplatform, VectorGuard, osint_bot, TelePlay, aibot, gifts_mvp, StoryFetchBot, project01) · **Metod:** ultracode workflow (18 agent: mine→transfer→synthesize) · 72 g'oya → 33 fresh

Chief Architect hisoboti. 33 g'oya sibling Telegram loyihalaridan (tgplatform, VectorGuard, osint_bot, TelePlay, aibot) qazib olindi va Tezkino'ning **haqiqiy fayllariga** taqqoslandi. Har bir da'vo kod bilan tasdiqlangan — quyida faqat Tezkino'ga **hali o'tmagan** yoki **noto'g'ri o'tgan** naqshlar. Til: bo'lim intro'lari o'zbekcha, texnik atamalar inglizcha (repo konvensiyasi).

> **Diqqat (halollik):** ro'yxatdagi 33 g'oyaning aksariyati Tezkino'da **allaqachon bor va yaxshiroq** qilingan (quality selector, server-state favorites/resume, notifications dedup engine, For-You rail, moderation/takedown, dual-store dialect-flexible core, tz-normalized time_utils). Bu hisobot ularni takrorlamaydi — faqat **real bo'shliqlarga** e'tibor beradi. Marginal yoki N/A g'oyalar oxirida ochiq belgilangan.

---

## 1. Executive summary — eng katta leverage (5 ta)

1. **Resume-on-load (RESTORE yarmi).** Tezkino progressni **yozadi** lekin qайta ochilganda **tiklamaydi** — `WatchPlayer.tsx:99` dagi `resumeAt` faqat quality-switch reload uchun ishlatiladi, birinchi yuklashda emas. Qaytgan tomoshabin har safar 0 dan boshlaydi. `high` value, `S` effort, PO-gate yo'q — bugun quriladigan eng arzon professional yutuq.
2. **Telegram-side startup preflight.** `/readyz` faqat ikki DB'ni ping qiladi (`observability.py:91`), Telegram tomonini umuman tekshirmaydi — funnel aynan shu yerda jimgina o'ladi (bad token, disconnected pool, noto'g'ri storage channel). Deploy/HTTPS hali yo'q ekan, bu `high`/`S`.
3. **FloodWait-aware pool + retry/circuit-breaker.** `telegram.py:66` pool'da rotation ham, FloodWait handling ham yo'q — 2GB stream client[0] da FloodWait'ga urilsa butun trafik to'xtaydi. Membership check (CHANNEL_GATED) va file forward ayni damda har qanday Telegram nuqsonida qattiq fail-closed bo'ladi.
4. **Durable notification/broadcast trigger (cron→curl o'rniga DB job).** `run_reminders.sh` cron→curl→in-process qiladi; broadcast o'rtasida crash bo'lsa trigger yo'qoladi, HTTP timeout shifti bor. DB job row restart-safe qiladi.
5. **Bot UI i18n catalog + injected `t()`.** `funnel.py:155` da `"Welcome to Tezkino!"` — inglizcha literal, CLAUDE.md ning "UI matnlari o'zbekcha" qoidasini buzadi. Bir string catalog + `t()` middleware bu qarzni yopadi va professional, izchil ovoz beradi.

---

## 2. Dedup — takrorlangan g'oyalar (birlashtirildi)

Berilgan JSON'da barcha `from` maydonlari `"Tezkino"` (allaqachon Tezkino tiliga tarjima qilingan), lekin `maps_to`/`how` matnlaridagi manba loyiha izlari bo'yicha **bir xil naqsh bir necha marta** paydo bo'ladi. Birlashtirildi:

| Birlashgan naqsh | Takroriy g'oyalar (idx) | Manbalar |
|---|---|---|
| **Telegram Stars (XTR) billing flow** — `answer_invoice(XTR, provider_token='')` → pre_checkout(ok) → successful_payment → append-only ledger, payload-over-amount trust | #3 (Stars flow), #22 (Stars/Gifts field map), #27 (free-tier metering + Stars) | tgplatform `bot/handlers/billing.py`, osint_bot `core/pricing.py`+`bot.py` |
| **Single-anchor "wizard message" in-place FSM** — bitta tracked message'ni step'lar bo'ylab edit, edit fail bo'lsa fresh send | #4 (onboarding stepper), #6 (wizard FSM) | tgplatform onboarding, tgplatform wizard |
| **Dialect-agnostic upsert helper** — pg/sqlite `ON CONFLICT` bir joyda | #2 (upsert helper), #17 (SAVEPOINT idempotent upsert) — bir-birini to'ldiradi | tgplatform `BaseRepository`, VectorGuard core |
| **Retry + backoff durable delivery** — exponential backoff, dead-letter/terminal state | #7 (durable job queue), #13 (self-healing loop), #24 (DB cross-process queue) | tgplatform queue, aibot loop, osint_bot `sync_queue.py` |
| **Telegram API resilience wrapper** — retry/backoff + circuit-breaker per-bot | #5 (FloodWait pool), #12 (circuit breaker middleware), #22 (fld() reader) | tgplatform pool, tgplatform middleware |

Amaliy natija: **billing** bo'yicha uchta g'oya = bitta ADR-014 build-order reference (qayta hal qilinmaydi); **wizard/onboarding** = bitta `_edit_wizard_message()` helper; **upsert** = bitta `query_utils.upsert()` (SAVEPOINT-retry ichida); **resilience** = bitta request-middleware + pool policy.

---

## 3. Klasterlar (themes) + tavsiya jadvallari

### 3.1 UI/UX — professionallik lever'lari

O'zbek kinoteatr "professional mahsulot" bo'lib ko'rinishi PO ning aniq talabi. Bu yerda eng arzon polish yutuqlar — hech biri funnel/access'ga tegmaydi (bittasi bundan mustasno, quyida belgilangan).

| Idea | Source(s) | Maps to | Value | Effort | PO-gate? | Recommendation |
|---|---|---|---|---|---|---|
| **Resume-on-load + "Davom ettirdik — MM:SS" banner** (95% guard) | TelePlay | `WatchPlayer.tsx` onLoadedMetadata seek + `resume.ts` DONE_RATIO reuse | high | S | Yo'q | **BUGUN QIL.** RESTORE yarmi yo'q — `resumeAt` faqat quality-switch reload'da. `resumeSeconds` prop uzat, `>MIN && <95%` bo'lsa `currentTime` ga seek, 2-3s toast. Eng katta professional/arzon nisbat. |
| **Unsupported-codec fallback panel** (gate-SAFE subset) | TelePlay | `WatchPlayer.tsx` onError faqat `hapticNotify('error')` — hech nima ko'rsatmaydi | medium | M | Yo'q (subset) | onError → `video.error.code` tekshir, halol o'zbek copy: "Bu format brauzerda ochilmadi — boshqa sifatni tanlang". **VLC/download handoff variantini QILMA** — u ticket gate'ni chetlab o'tadi (§3.6 PO). |
| **Windowed virtualizer** (responsive poster grid) | Tezkino legacy `src/views/virtualGrid.js` | `ContentRail.tsx` `useCatalogBrowseInfinite` — windowing yo'q | medium | M | Yo'q | Katalog o'sganda "Barchasi" filtered grid yuzlab `PosterCard` DOM to'playdi. Legacy `virtualGrid.js` tayyor reference — kichik React hook'ga port qil. Katalog kichik ekan kutish mumkin. |
| **Custom-emoji registry** (branded film iconography) | tgplatform | `tgbot/markup.py` `md_to_html` chokepoint + funnel/help copy | low | M | Yo'q | Nice-to-have branding; funnel lever emas. `md_to_html` bitta chokepoint ekan `ce()` helper toza tushadi. Past prioritet. |

**Aniq polish yutuqlar (call-out):** (1) resume banner — qaytgan tomoshabinni "bu mahsulot meni eslaydi" hissi bilan ilib qoladi; (2) codec fallback — "brauzer qo'llab-quvvatlamaydi" degan xom matnni ishonchli, harakatga chorlovchi panelga aylantiradi; (3) bot typing-indicator (§3.2) — Instagram/TikTok'dan kelgan sovuq mehmon birinchi taassurotini insoniy qiladi.

### 3.2 Bot flow

| Idea | Source(s) | Maps to | Value | Effort | PO-gate? | Recommendation |
|---|---|---|---|---|---|---|
| **Stale-keyboard catch-all fallback router** (oxirgi registrito'r) + callback_data suffix validation | VectorGuard | `tgbot/__init__.py` build_dispatcher — terminal fallback yo'q | medium | S | Yo'q | **Quick win.** Eski cached keyboard scheme o'zgarsa client spinner osilib qoladi. Oxirgi Router qo'sh: `callback.answer()` + log. filemanager callback suffix'larni digit-validate qil (`/file` allaqachon qiladi, callback'lar yo'q). |
| ~~**Human-latency typing simulation**~~ (mark-read + TYPING + qisqa sleep) | aibot | `funnel.py` start/promo/help | medium | S | Yo'q | **❌ QURILGAN, KEYIN OLIB TASHLANGAN (PO, 2026-07-20) — qayta qurmang.** `typed_answer()` helper `c1f65b8` da qo'shilgan edi. `min(1+len/60, 2.5)` cap 91 belgida to'yinar ekan — ya'ni har javob tekis 2.5s pauza qilardi, ~100ms haqiqiy server ishiga qarshi. PO maksimal tezlikni tanladi: helper butunlay o'chirildi, funnel to'g'ridan-to'g'ri `message.answer()` ishlatadi. `tests/test_tgbot_funnel_speed.py` qaytib kelishini bloklaydi. |
| **Single-anchor wizard message FSM** (bitta message step'lar bo'ylab edit) | tgplatform | `filemanager.py` rename/new-folder prompts + `funnel.py` login/logout | medium | M | Yo'q | Har step `message.answer()` — xabarlar izi qoladi. `wizard_message_id` FSM state + `_edit_wizard_message()` helper. Shared-entrypoint idea login uchun (3 surface'dan trigger). |
| **Onboarding stepper** (●●○○○ progress, bitta edit-in-place message) | tgplatform | `funnel.py:139` start_plain — hozir statik emoji wall | medium | M | ~Yo'q | Persona-tone map'ni tashla (single cinema). Faqat edit-in-place mexanizmi: 3-qadam first-run guide. **PO gate faqat** copy value prop'ni boshqacha joylashtirса. |

### 3.3 Monetization — hammasi PO gate (ADR-014 DECIDED, deferred)

Bu klasterdagi hech nima hozir qurilmaydi. Bu Stars flow'ining **reference skeleton**'lari — ADR-014 un-defer bo'lganda step 3 (Stars adapter) uchun. Qayta hal qilinmaydi.

| Idea | Source(s) | Maps to | Value | Effort | PO-gate? | Recommendation |
|---|---|---|---|---|---|---|
| **Telegram Stars (XTR) billing flow reference** | tgplatform, osint_bot | `entitlement.py` PREMIUM/PPV stub + yangi billing handler | high | L | **Ha** | ADR-014 build step 3 reference. `provider_token=''`/XTR detali + payload-over-`total_amount` trust'ni to'g'ri qiladi. Verbatim reference sifatida sakla; hozir yozma. |
| **Stars/Gifts field map** (narrow slice) | tgplatform | ADR-014 Stars adapter schema | high | L | **Ha** | Gift resale/scarcity'ni **tashla** — Tezkino film access sotadi. Faqat invoice/successful_payment field surface + read-vs-write method inventory'ni ol. |
| **Free-tier metering + Stars** (history rows'dan quota) | osint_bot | `entitlement.py` PayPerFilmGate + view-tracking rows | high | XL | **Ha** | Metering shape Tezkino view-tracking'ga toza mos. Har free-limit/per-film narx/balance modeli funnel biznes qarori. Reference skeleton, hozir yozma. |

### 3.4 Technical — resilience va reliability

| Idea | Source(s) | Maps to | Value | Effort | PO-gate? | Recommendation |
|---|---|---|---|---|---|---|
| **FloodWait-aware round-robin pool** (per-client cooldown, lazy build) | tgplatform | `telegram.py:66` pool — rotation/FloodWait yo'q | high | M | Yo'q | 2GB stream client[0] FloodWait'da butun trafik to'xtaydi. `acquire()`/`mark_flood_wait()` naqshi; per-tenant Fernet layer'ini tashla (token'lar settings'dan). |
| **Retry + circuit-breaker request middleware** | tgplatform | `tgbot/__init__.py` Bot middleware + `telegram.py` get_chat_member/forward | high | M | Yo'q | Eng katta payoff CHANNEL_GATED membership check va forward'da — hozir har Telegram hiccup'da qattiq fail-closed. `observability.py` Prometheus registry'ga emit. |
| **SAVEPOINT-retry idempotent upsert** (begin_nested + IntegrityError re-read) | VectorGuard | `bot_common.py:83` get_or_create_user — SAVEPOINT guard yo'q | medium | S | Yo'q | **Quick win.** Ikki tez /start (deep-link + button) yoki platform+core double-write duplicate `telegram_id` INSERT'ni race qiladi. tz yarim allaqachon bor. |
| **Dialect-agnostic `upsert()` helper** | tgplatform | `core/db/utils/query_utils.py` yangi + 3 upsert_* caller | medium | M | Yo'q | tenant_id machinery'ni **butunlay tashla** (single-tenant). Faqat dialect-abstraction. Uch qo'lda-yozilgan upsert'ni bitta conflict site'ga yo'nalt. Behavior-identical, mavjud testlar qamraydi. |
| **`fld()` multi-name attribute reader** | tgplatform | `entitlement.py:104` getattr(member,'status'/'is_member') + `notifications.py:187` ad-hoc getattr | medium | S | Yo'q | Pyrogram field rename'laridan himoya. Ad-hoc getattr fallback'larni bitta helper orqali yo'nalt. Ayniqsa kelgusi Stars parsing uchun. |
| **FILE_REFERENCE_EXPIRED handling** (ref-renewal, last-resort reupload) | osint_bot | `telegram.py` forward_to_storage_channel + `streaming.py` | medium | M | Yo'q | Multi-GB movie ekan **ref-renewal'ni afzal ko'r** (`get_messages` bilan yangila), full re-download'ni faqat genuinely-expired case uchun. Targeted except, butun osint_bot flow'ni emas. |
| **Anti-ad ML classifier** | osint_bot | **N/A** | low | L | Yo'q | **Tashla.** Tezkino bot private funnel — group message surface yo'q. Faqat public comments/reviews chiqsa reusable seed. |

### 3.5 Growth

| Idea | Source(s) | Maps to | Value | Effort | PO-gate? | Recommendation |
|---|---|---|---|---|---|---|
| **Progressive onboarding upsell** (first-action peak-intent, DB-idempotent) | tgplatform | `notifications.py` dedup + first_watch_at column | high | M | **Ha** | Dedup infra bor (NotificationLog unique). first_watch_at column + birinchi watch'dan keyin bitta "follow/premium" CTA. **Funnel change** — mahsulot birinchi-watch'da nima qilishini o'zgartiradi. |

### 3.6 Architecture / DevOps

| Idea | Source(s) | Maps to | Value | Effort | PO-gate? | Recommendation |
|---|---|---|---|---|---|---|
| **Telegram-side startup preflight** (structured dict: token/pool/get_me/storage channel) | osint_bot | `observability.py:86` check_readiness — faqat 2 DB | high | S | Yo'q | **Quick win, top prioritet.** Funnel jimgina shu yerda o'ladi. Fail-soft (warning, 500 emas) — "boot without Telegram" dizaynini saqla. Deploy hali yo'q ekan to'g'ridan-to'g'ri dolzarb. |
| **Durable DB job trigger** (cron→curl o'rniga job row + drain) | osint_bot | `run_reminders.sh` + `admin_notify.py` + `workers.py` | high | M | Yo'q | Restart-safe (crash mid-broadcast resume qiladi), HTTP timeout shifti yo'q, trigger delivery'dan ajratilgan. `COMMIT_EVERY=25` checkpointing bilan tabiiy juftlashadi. |
| **Retry+backoff + dead-letter (narrow)** for notifications | tgplatform | `notifications.py:186` FloodWait bir marta retry qiladi keyin taslim | medium | M | Yo'q | To'liq queue engine emas (overkill). Faqat bounded retry+backoff + "failed after N" terminal state (hozir jimgina skip sifatida sanaladi). |
| **Self-healing loop** (escalating backoff + traceback dedup) | aibot | `workers.py` _run_periodic — har fail'da fixed interval exception | medium | S | Yo'q | **Quick win.** Persistent DB outage log'ni spam qiladi va buzilgan dependency'ni har 5 min uradi. Per-job consecutive-failure backoff + one-liner collapse. |
| **Non-critical startup** (webhook/menu/client best-effort) | aibot | `main.py` lifespan | medium | S | Yo'q | Naqsh qisman bor (`build_bot` token guard, `_DisconnectedClient`). Menu registration + polling'ni retryable qil, Telegram outage /api va /v1/play'ni yiqitmasin. |
| **i18n catalog + injected `t()` middleware** | tgplatform | `funnel.py:155` "Welcome to Tezkino!" inglizcha literal | medium | L | Yo'q (refactor) | CLAUDE.md "o'zbekcha" qoidasini buzayotgan aralash literal'larni tuzatadi. Bitta InjectContext middleware + flat uz catalog. Russian **copy** qo'shish keyin PO qaror; refactor sof texnik. |
| **systemd/compose Restart=always** | aibot | Repo root deploy — HTTPS hali yo'q | medium | M | Yo'q | Literal .service zaif fit (container'larga ketyapti). Reusable: `Restart=always` + `network-online.target` + unbuffered journald log + HTTPS reverse proxy (Mini-App talab qiladi). |
| **Live-Telegram E2E probe** (userbot session + capture middleware) | tgplatform | `tests/` unit-only + `telegram.py` MTProto bor | medium | L | Yo'q | /start→promo→access→web funnel'ning true E2E yo'q — revenue attribution aynan shu yo'lda (ADR-010 §18.1). `scripts/probe_start_e2e.py`, CI'dan tashqarida (live-only). |
| **One-time nonce on ticket** (HMAC initData ustiga single-use) | VectorGuard | `public_stream.py` /v1/ticket + `webapp_auth.py` | medium | M | **Ha** | HMAC+freshness allaqachon kuchli. FREE_PUBLIC uchun overkill; PAY_PER_FILM/PREMIUM'da paid ticket single-issue bo'lishi kerak. §18.4/§18.7 kelguncha defer; access issuance'ga tegadi. |
| **Multi-bot white-label registry** | tgplatform | `config.py` all_bot_tokens | low | XL | **Ha** | **Tashla** (roadmap'da bo'lmasa). Single-brand cinema uchun kerak emas; tenant bots = product direction. |
| **claude -p CLI inference** | aibot | Hozir LLM surface yo'q | low | L | **Ha** | Note-for-later. Faqat PO-approved AI feature (auto-synopsis/tagging) kelsa. |
| **Owner takeover** (userbot outgoing mute) | aibot | **N/A** | low | XL | Yo'q | **Tashla.** aiogram bot alohida bot account — "owner typing in same chat" tushunchasi yo'q. |

---

## 4. Quick wins — hoziroq quriladi (high-value, S/M, PO-gate yo'q)

Prioritet tartibida. Hech biri funnel/access/monetization'ga tegmaydi — Chief Architect o'zi hal qiladi.

| # | Win | Fayl | Effort | Nega birinchi |
|---|---|---|---|---|
| 1 | **Resume-on-load + banner** | `WatchPlayer.tsx` onLoadedMetadata | S | Eng katta professional/arzon nisbat; qaytgan tomoshabinni ilib qoladi |
| 2 | **Telegram startup preflight** (`/readyz` kengaytir) | `observability.py:86` | S | Funnel jimgina o'ladigan joyni ko'rinadigan qiladi; deploy oldidan zarur |
| 3 | **FloodWait pool + retry middleware** | `telegram.py`, `tgbot/__init__.py` | M | CHANNEL_GATED + 2GB stream'ni Telegram hiccup'dan himoyalaydi |
| 4 | **Durable notification job trigger** | `workers.py`, `admin_notify.py` | M | Broadcast crash-safe; cron→curl shiftini olib tashlaydi |
| 5 | **Stale-keyboard catch-all + typing indicator** | `tgbot/__init__.py`, `bot_common.py` | S | Osilib qolgan spinner'ni tuzatadi; bot insoniy his beradi (birinchi taassurot) |
| 6 | **SAVEPOINT-retry user upsert** | `bot_common.py:83` | S | Double /start / platform+core double-write race'ni yopadi |
| 7 | **Self-healing worker loop** | `workers.py` _run_periodic | S | DB outage'da log-spam + broken-dep hammering'ni to'xtatadi |
| 8 | **Codec fallback panel** (gate-safe subset) | `WatchPlayer.tsx` onError | M | Xom "unsupported" matnni ishonchli panelga aylantiradi |
| 9 | **i18n catalog + `t()`** (uz-only) | `funnel.py`, `tgbot/__init__.py` | L | CLAUDE.md o'zbek-only qoidasini bajaradi; RU uchun toza seam |

**Tavsiya qilingan sp'rint tartibi:** 1→2→5→6→7 (barcha S, bir kunda tugaydi) keyin 3→4→8 (M) keyin 9 (L, tozalash qarzi).

---

## 5. PO qarorlari kerak — toza savollar

Bu idealar monetization/funnel/access'ni o'zgartiradi. **Hech biri Chief Architect tomonidan yakka hal qilinmaydi** — `/product-council` gate orqali o'tadi. Toza savol shaklida:

1. **First-watch upsell (Growth #8).** Tomoshabin birinchi filmni ko'rgan zahoti bitta "shu titr'ni kuzat / premium'ga o't" CTA yuborsakmi? Bu funnel birinchi-watch xatti-harakatini o'zgartiradi. → *Savol: birinchi-watch peak-intent momentini upsell uchun ishlatamizmi, yoki toza tomosha tajribasini saqlaymizmi?*

2. **In-app membership re-verify (CHANNEL_GATED UX).** "Kanalga qo'shil" tugmasi + auto-retry qo'shsak, dead-end message'ni tugatilgan funnel qadamiga aylantiradi. Bu free-tier access funnel UX. → *Savol: CHANNEL_GATED gate'ni statik "qo'shil, keyin qayta urin"dan live re-check'ga o'zgartiramizmi?*

3. **Codec fallback — VLC/download handoff (access exposure).** TelePlay versiyasi `vlc://<url>` + Download beradi — bu **unauthenticated public link** orqali entitlement/ticket gate'ni chetlab o'tadi (Constitution Rule 5). → *Savol: gated bo'lmagan external URL'ni qayta ochamizmi? (Gate-safe subset — "boshqa sifat tanlang" — bu PO'siz ham ketaveradi.)*

4. **Onboarding stepper copy positioning.** Edit-in-place mexanizmi PO'siz ketadi, LEKIN yangi first-run copy cinema value prop'ni boshqacha joylashtirsa. → *Savol: /start welcome copy'ni qayta yozamizmi (value prop framing), yoki faqat delivery'ni (wall→stepper) yaxshilaymizmi?*

5. **Payments (ADR-014, deferred).** Stars flow reference'lari (Stars billing, field map, free-tier metering) DECIDED-lekin-deferred. Hech qanday narx/free-limit/balance modeli hali build qilinmaydi. → *Savol: ADR-014'ni un-defer qilib Stars adapter (step 3)'ni boshlaymizmi, yoki deferred qoldiramizmi?*

6. **Per-ticket nonce (paid access).** PAY_PER_FILM/PREMIUM live bo'lganda paid ticket single-issue bo'lishi kerak (replay himoyasi). → *Savol: bu §18.4/§18.7 payments build bilan birga rejalashtiriladimi?*

---

## 6. Halol "o'tkazmaslik" ro'yxati (marginal / N/A / allaqachon yaxshiroq)

- **Anti-ad ML classifier, Owner takeover** — N/A. Tezkino bot private funnel; group/userbot surface yo'q. Tashla.
- **Multi-bot white-label registry** — roadmap'da tenant bots yo'q ekan XL behuda. Tashla.
- **claude -p inference** — LLM surface yo'q; note-for-later.
- **Custom-emoji registry** — nice-to-have branding, funnel lever emas; past prioritet.
- **Windowed virtualizer** — real bo'shliq, lekin katalog kichik ekan `M` effort'ni katalog o'sguncha kutish oqilona.
- **Allaqachon yaxshiroq (transfer QILMA):** tz-normalized time (`time_utils` as_naive_utc), dual-store dialect-flexible core (ADR-004/006), notification dedup=at-least-once + COMMIT_EVERY crash-safety, no-cache membership re-check har /v1/ticket'da, 95% DONE_RATIO guard, quality selector, For-You genre-affinity rail, Mini-App native haptics/theme. Bu naqshlarning "manba" versiyalari Tezkino qilganidan zaifroq — port qilma.