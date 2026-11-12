# Tezkino — Business Architecture

**Sana:** 2026-07-17 · **Holat:** DRAFT — Product Owner tasdig'ini kutadi · **Maqsad:** `PRODUCT.md` (vizyon) va
`docs/architecture/` (texnik) orasidagi bo'shliqni to'ldirish — **biznes oqimini muzlatish**.

> Bu hujjat qaror QABUL QILMAYDI — har biznes qarori uchun variant + trade-off + tavsiya beradi va oxirida
> **faqat Product Owner tasdiqlashi kerak** bo'lgan qarorlar ro'yxatini chiqaradi (§18). Texnik platforma tayyor
> (11 modul, `docs/architecture/module-status.md`); yetishmayotgani — **biznes modeli muzlatilishi**.

---

## 1. Biznes mohiyati
Tezkino — kino KO'RSATISH xizmati EMAS. U **marketing → kirish → monetizatsiya funneli**. Asosiy aktiv — kino emas,
balki **oqim**: ijtimoiy tarmoqdagi ko'rish → botga kelgan foydalanuvchi → ochilgan film → to'lov. Kino — o'lja
(hook), biznes — funnel + auditoriya + monetizatsiya.

## 2. Asosiy oqim (core funnel)
```
Instagram/TikTok reels  →  qisqa promo video + KOD (masalan "38124")
        ↓
Telegram bot (/start 38124  yoki  kod yuborish)
        ↓
KIRISH DARVOZASI (access gate):  [kanalga a'zolik]  va/yoki  [to'lov]  va/yoki  [premium]
        ↓
Preview / trailer  (ixtiyoriy)
        ↓
To'liq tomosha (stream — HMAC ticket bilan)
```
**Har o'q — o'lchanadigan konversiya nuqtasi** (§12). Bu funnel butun mahsulotning umurtqasi: katalog, bot,
payment, access policy, analytics — hammasi shunga xizmat qiladi.

## 3. Foydalanuvchi personalari
| Persona | Kim | JTBD | Monetizatsiya roli |
|---|---|---|---|
| **Skaner** | Reels ko'rib kod bilan kelgan yangi foydalanuvchi | "Shu filmни hoziroq ko'ray" | Funnel kirishi; kanal-a'zolik/to'lov konversiyasi |
| **Qidiruvchi** | Katalogni brauzer qiladigan qaytgan foydalanuvchi | "Nima ko'rsam?" | Retention; premium nomzodi |
| **Premium** | Pullik obunachi | "Reklamasiz, tez, eksklyuziv" | Barqaror daromad (MRR) |
| **Kontent-menejer** | Admin (film + kod qo'shadi) | "Katalogni boshqarish" | Operatsion (daromad emas) |
| **Homiy kanal** | Majburiy-a'zolik kanali egasi | "Obunachi o'sishi" | Reklama/o'sish inventari |

## 4. User Journeys (asosiy yo'llar)
- **Kod bilan kirish:** reels → kod → bot → [gate] → tomosha. (Skaner) — **eng muhim yo'l.**
- **Katalog brauzer:** cinema web/mini-app → browse/search → detail → [gate] → tomosha. (Qidiruvchi)
- **Premium:** obuna → gate'siz to'g'ridan tomosha + eksklyuziv. (Premium)
- **Admin:** login → film qo'shish (Admin API, ADR-008) → kod biriktirish → nashr. (Kontent-menejer)

## 5. Access Policy — kirish darvozasi (state machine)
Har film uchun kirish holati (kombinatsiyalanadi):
```
 PUBLIC ──────────────► WATCH            (bepul, ochiq)
 CODE_GATED ──kod──────► [keyingi gate yoki WATCH]
 CHANNEL_GATED ──a'zo──► [keyingi gate yoki WATCH]
 PAID ──to'lov─────────► WATCH
 PREMIUM_ONLY ──obuna──► WATCH           (faqat premium)
 Premium foydalanuvchi ─► barcha gate'larni O'TKAZIB YUBORADI (policy qarori — §18.4)
```
**Texnik holat:** core `EntitlementService` API-layerda (ADR-003 — core payment-agnostik). Bu darvoza hali
QURILMAGAN — biznes qarori muzlagach quriladi. Katalog o'qish allaqachon ommaviy (ADR-009); gate WATCH oldida.

## 6. Promo Code tizimi (PO savollariga variantlar)
| Savol | Variantlar | Tavsiya (trade-off) |
|---|---|---|
| Bir filmga nechta kod? | (a) 1 universal kod · (b) kampaniya bo'yicha ko'p kod | **(b)** — har reels/kanal uchun alohida kod → attribution (§12); narx: ko'proq boshqaruv |
| Bir martalikmi/qayta? | (a) reusable (ommaviy) · (b) one-time (per-user) · (c) N-marta | **(a) reusable + per-user claim** — kod ommaviy, lekin kirish user'ga bog'lanadi (abuz §15) |
| Kim yaratadi? | admin / kontent-menejer | **Admin** (Admin API kengaytmasi) — kod↔film mapping |
| Kim o'chiradi? | admin | Admin; + avto-expiry |
| Muddati tugaydimi? | (a) doimiy · (b) kampaniya muddati | **(b) ixtiyoriy expiry** — kampaniya nazorati; doimiy default |
| Ijt. tarmoq bo'yicha farq? | (a) bir kod hamma joyda · (b) kanal bo'yicha kod | **(b)** — Instagram vs TikTok vs kanal attribution |

> **DIQQAT:** hozirgi `LoginCode` (TV/device login, 8-belgi) — bu **BOSHQA** narsa. **Promo/film kodi** (numeric_id
> "38124" kabi) yangi domen: `PromoCode(code, mediacontent_id, campaign, source, expires_at, max_uses, uses)`.
> Katalogda `numeric_id` allaqachon bor (poster-scan) — promo kod shunga yoki alohida jadvalga bog'lanadi (§18.1).

## 7. Monetizatsiya modellari (levers)
| Model | Qanday | Daromad | Trade-off |
|---|---|---|---|
| **Kanal-a'zolik** | tomosha uchun homiy kanallarga a'zo bo'lish | bilvosita (kanal o'sishi → reklama sotish) | UX friksiya; abuz (a'zo bo'lib chiqish); o'sish kuchli |
| **Pay-per-film** | kod/film to'lov bilan ochiladi | to'g'ridan | past konversiya; impulsiv xarid mumkin |
| **Obuna (Premium)** | oylik to'lov → gate'siz + eksklyuziv | barqaror MRR | eng yaxshi LTV; boshda past adoption |
| **Reklama (pre-roll)** | bepul tierda reklama | CPM | UX; inventar kerak |
**Tavsiya (hybrid):** bepul katalog + **kanal-a'zolik gate** (o'sish dvigateli) + **Premium** (reklamasiz, gate'siz,
eksklyuziv) + tanlangan filmlarга **pay-per-film**. Reklama — keyingi bosqich. (§18.2 — PO tasdig'i)

## 8. Premium / Obuna
Premium NIMA beradi (variant to'plami — §18.4): reklamasiz · kanal-a'zoliksiz · kodsiz to'g'ridan tomosha ·
eksklyuziv/erta kirish · yuqori sifat (4K). **Trade-off:** premium hamma gate'ni o'tkazsa — sodda UX, lekin
kanal-o'sish (homiy) premium'da yo'qoladi. Narx/davr (oylik/yillik) — PO qarori.

## 9. Referral
Premium foydalanuvchi boshqasini olib kelsa: (a) ikkalasiga bonus kun · (b) taklif qiluvchiga kredit · (c) yo'q.
**Tavsiya:** (a) double-sided (viral koeffitsient), fraud-cap bilan (§15). Analytics: referral funnel (§12).

## 10. Reklama modeli
Bepul tier: pre-roll (film oldidan) yoki homiy-kanal (§7). Inventar = auditoriya (funneldan). O'lchash: impression,
CTR. **Trade-off:** to'g'ridan reklama (CPM) vs kanal-o'sish (homiylik) — ikkinchisi Telegram ekotizimiga mos.

## 11. Kontent hayotiy sikli (content lifecycle)
```
Admin qo'shadi (draft, is_published=false)
   → kod/kanal/narx biriktiriladi (access policy)
   → NASHR (is_published=true → ommaviy katalog, ADR-009)
   → [eksklyuziv oyna: erta/premium-only]
   → umumiy katalog
   → takedown (huquq egasi so'rovi / muddat tugashi)
```
**Texnik:** Admin API (ADR-008) create/update/**set_published**/delete tayyor. Eksklyuziv-oyna + access-policy
biriktirish — yangi (§18). Takedown = `set_published(false)` yoki delete (audit bilan).

## 12. Analytics / Funnel / KPIlar
**Eng katta aktiv — funnel o'lchovi.** Har bosqich event sifatida yoziladi:
```
reels_view → bot_start(code) → gate_shown → gate_passed(channel/pay) → preview → watch_start → watch_complete → payment
   1.2M          43k              38k(kod)        18k                     12k        9k            6.3k             820
```
**KPIlar:** kod→bot konversiya · gate→tomosha · tomosha→to'lov · CAC (reels bo'yicha) · LTV · MRR · retention (D1/D7/D30)
· referral koeffitsient. **Attribution:** har event kod/kampaniya/source bilan teglanadi → qaysi video/kod/kanal
ishlayotganini bilish. **Texnik:** yangi `AnalyticsEvent` (yoki tashqi — PostHog/ClickHouse) — §18.6.

## 13. Admin Workflow
Kontent-menejer 100 film qo'shsa: (1) Admin API bilan film create (ADR-008) · (2) har filmga promo kod(lar) yaratish
(kampaniya/source bilan) · (3) access policy (kanal/narx/premium) belgilash · (4) nashr. **Kim kod yaratadi:** admin
(default) yoki avtomatlashtirilgan (film qo'shilganda auto-kod). Kod-boshqaruv UI (Admin Panel kengaytmasi) — kerak.

## 14. Fraud / Abuse Prevention
| Xavf | Mitigatsiya |
|---|---|
| Kod Telegram kanallarda tarqaldi | per-user claim + rate-limit + max_uses + expiry; premium'ga surish |
| Kanalga a'zo bo'lib darrov chiqish | tomosha oynasida a'zolik tekshiruvi (bir marta emas, davriy §18.3) |
| Multi-account (bepul abuz) | device/IP + telegram_id heuristik; premium konversiya |
| To'lov firibgarligi | provayder (Payme/Click) + idempotent + reconciliation |

## 15. Legal & Moderation
Film egasi olib tashlashni so'rasa → **takedown SLA** (set_published=false darhol + audit). Kontent huquqlari
(litsenziya) — har film uchun (metadata). Yosh-cheklovi (rating) — mavjud `rating` maydoni + policy. DMCA-uslub
jarayon — PO/legal.

## 16. Growth Strategy
Kanal-a'zolik gate = o'z-o'zini kuchaytiruvchi o'sish (homiy kanallar obunachi oladi → reklama inventari). Referral
(§9). Reels kampaniyalari (attribution bilan optimallashtiriladi — §12). Viral: "kod bilan ulash".

## 17. Texnik moslik (biznes → kod)
| Biznes | Bor | Kerak |
|---|---|---|
| Katalog/qidiruv | ✅ (ADR-006/007/009) | — |
| Admin (kontent) | ✅ (ADR-008) | promo-kod boshqaruvi |
| Stream (himoyalangan) | ✅ (HMAC ticket) | entitlement-check ticket oldidan |
| Auth/identity | ✅ (JWT + telegram) | — |
| **Entitlement/Access gate** | ❌ (core payment-agnostic, ADR-003) | `EntitlementService` (API-layer) |
| **Promo code (film)** | ❌ | `PromoCode` domeni + bot flow |
| **Payment** | ❌ (deferred) | Payme/Click integratsiya + reconciliation |
| **Subscription/Premium** | ❌ | obuna domeni + billing |
| **Channel-membership gate** | ❌ | Telegram getChatMember tekshiruvi |
| **Analytics** | ❌ | event pipeline |
> Muhim: core **to'lovni bilmaydi** (ADR-003 D2) — bularning HAMMASI API/platform qatlamida quriladi. Kod tayyor
> zamin (katalog + admin + stream + auth) ustiga monetizatsiya qatlami qo'shiladi.

---

## 18. 🚦 Product Owner Decision List (faqat siz tasdiqlaysiz)
Har biri texnik ishni ochadi/yopadi. Tavsiya berilgan — "tasdiqlang" desangiz shunga qurilaman.

**18.0 — Ilk `/start` tajribasi (20 qaror).** ✅ **HAL QILINDI → ADR-023** (2026-07-20, interaktiv PO sessiyasi).
Funnel kirish nuqtasining har bosqichi qoplandi: gate PLAY chegarasida qoladi, katalog gate'siz ko'rinadi,
1 ta film bepul, Mini App birlamchi CTA, gate qayta urinishi holatni saqlaydi. **Ikkita model o'zgarishi:**
(a) **gate endi daromad inventari** — cheklanmagan hamkor kanal/guruh sotiladi, bir vaqtda 3 tadan aylanma
ko'rsatiladi; (b) premium gate ekranida taklif qilinadi. *Ochadi:* slot boshqaruvi admin paneli, per-kanal
qo'shilish hisobi, bepul kvota mantig'i, `last_active` tuzatish (real raqam ko'rsatishdan oldin).
*Diqqat:* premium × sotilgan slot kannibalizatsiyasi — ADR-023 CPA hisob-kitobini tavsiya qiladi.

**18.1 — Promo kod domeni.** ✅ **HAL QILINDI → ADR-010** (2026-07-17). Alohida `PromoCode` jadval (b) —
attribution + kampaniya + expiry + max_uses. `numeric_id`ni qayta ishlatish emas. *Ochadi:* promo domeni + bot flow.

**18.2 — Monetizatsiya modeli.** ✅ **HAL QILINDI → ADR-010** (2026-07-17, product-council). **Hybrid:**
kanal-a'zolik = bepul kirish + Premium (oylik) + tanlangan pay-per-film. **Reklama — kechiktiriladi** (auditoriya yetguncha).

**18.3 — Kanal-a'zolik siyosati.** ✅ **HAL QILINDI → ADR-010 + ADR-011** (2026-07-17). Birlamchi bepul-gate =
kanal-a'zolik + promo kod; a'zolik **davriy tekshiriladi**; Premium bypass qiladi. Gate **PLAY (ticket)
chegarasida**, per-title access-policy bilan (`FREE_PUBLIC`/`CHANNEL_GATED`/`PREMIUM`/`PAY_PER_FILM`); katalog
ko'rish ochiq qoladi (ADR-009). *Ochiq:* qaysi kanal (`entitlement_channel_id` config) + viewer-identity plumbing.

**18.4 — Premium nima beradi + narx.** ✅ **HAL QILINDI → ADR-014** (2026-07-18, product-council). Premium =
gate-siz bypass (broad `EntitlementGrant` scope='premium'). Narx **config-driven** (so'm, PPP) — PO xohlagan
paytda o'zgartiradi (two-way door). Model: Hybrid (bepul channel-gated + PPV + ixtiyoriy Premium).

**18.5 — Film ochilishi UX.** Kod kiritilgach: (a) avto-tomosha · (b) preview → gate · (c) trailer → gate → tomosha.
**Tavsiya: (b)** — preview retention + gate konversiya.

**18.6 — Analytics yondashuvi.** ✅ **HAL QILINDI → ADR-021** (2026-07-20, product-council). **(c) ikkalasi to'liq:**
tashqi mahsulot-analitikasi (SPA voqealari, dashboard) + ichki `AnalyticsEvent` (server voqealari, source of truth).
Tavsiya (b) edi; PO (c) ni tanladi. Chegaralar: voqea jurnali **API qatlamida** (core o'lchov-agnostik qoladi),
tashqi provayderga PII yuborilmaydi (faqat hash), yozish **fail-soft** — so'rovni hech qachon bloklamaydi.

**18.15 — Gate ko'lami.** ✅ **HAL QILINDI** (2026-07-20). **Butun katalog (9276) `CHANNEL_GATED`** —
kanal `@tezkinotop` (`-1004392657194`). ADR-010 + ADR-020 ning qo'llanilishi. Rad etilgan: bepul namuna +
qolgani gated. *Yozib qo'yilgan risk:* taqqoslash bazasi yo'q → gate bounce'ga ta'sirini o'lchab bo'lmaydi.

**18.7 — To'lov provayderi.** ✅ **HAL QILINDI → ADR-014** (2026-07-18, product-council). **Uchalasi parallel:**
Telegram **Stars** (mobil Mini-App digital-goods, ~30%) + **Payme** + **Click** (karta, Uzcard/Humo, ~2-3%).
`PaymentProvider` interfeysi ortida (two-way door). Build: viewer-bound ticket → EntitlementGrant → Stars → Payme/Click.

**18.8 — Referral & fraud siyosati.** ✅ **HAL QILINDI → ADR-014** (2026-07-18, product-council). **Kontent-krediti
(naqd EMAS):** faqat to'lovli konversiyada, clawback + per-referrer cap. Naqd/withdrawable mukofot — xavfsizlik
VETO. Checkout MVP'dan KEYIN quriladi.

**18.9 — Legal/takedown SLA.** ✅ **HAL QILINDI → ADR-013** (2026-07-17, product-council). **Notice-and-takedown:**
har filmda shikoyat/mualliflik-huquqi knopkasi (bot + mini-app) → admin ko'rib chiqadi → `set_published(false)`
yoki delete (audit bilan). Content: Hybrid serving (proxy default + premium download) · manba AsilMedia+Uzmovie
(litsenziya)+YouTube embed · to'liq avto-ingest 10,347 title. Batafsil: ADR-013.

**18.10 — Eksklyuziv oyna.** Bor/yo'q + davomiyligi (masalan premium'ga 7 kun erta). **Tavsiya:** ixtiyoriy per-film oyna.

**18.11 — Discovery / personalizatsiya ("Siz uchun" rail).** ✅ **HAL QILINDI → ADR-015** (2026-07-18, product-council).
**V1 = client-side janr-affinity:** foydalanuvchining top janri (resume/favorite'lardan) → shu janr ichida
popularity/rating-sort bilan mavjud catalog query. Anonim/bo'sh signal → rail yashirin (rail-02 popularity beradi).
Matn neytral "Siz uchun". 0 schema, 1-commit qaytariladi, core tegilmaydi. **Scope'dan tashqari:** collaborative
filtering (interaction-event log yo'q — metadata gate'ni buzadi); server `/api/me/recommendations` endpoint (keyingi bosqich).

**18.12 — CHANNEL_GATED join/verify UX.** ✅ **HAL QILINDI → ADR-016** (2026-07-18, product-council). Statik
"qo'shil, keyin qayta urin" dead-end → "📢 Kanalga qo'shil" URL + "✅ Tekshirish" (live re-check, mavjud gate,
fail-closed). Per-user rate-limit (shared-breaker self-DoS himoyasi). Mini-App-first, core tegilmaydi. §18.3'ni to'ldiradi.

**18.13 — First-watch upsell.** ✅ **HAL QILINDI → ADR-017** (2026-07-18, product-council). Birinchi tomoshadan keyin
1 CTA: follow + soft premium eslatma. Dedup-key marker (0 schema), signal autentifikatsiyalangan watch'ga bog'lanadi
(views_count EMAS — inflatable), umumiy matn (maxfiylik), opt-in. Durable notif queue qayta ishlatiladi.

**18.14 — Kontent xizmati qatlamlari.** ✅ **HAL QILINDI → ADR-020** (2026-07-20, product-council). **Ikki qatlam:**
bepul = `proxy` manba (`FREE_PUBLIC`/`CHANNEL_GATED`, 9276 title — funnel jozibasi); pullik = `telegram` storage
(`PREMIUM`/`PAY_PER_FILM`, curated ~200–500 top title). Pullik kontent **hech qachon** proxy'dan xizmat qilinmaydi
(ADR-018 VETO). Rad etildi: to'liq storage migratsiyasi (≈7.2 TB, 3–6 hafta, bir yo'nalishli eshik) va katalogni
qisqartirish (funnel zaiflashadi). *Shartlar:* A1 backfill · legacy Node proxy dekomissiyasi · id-space tuzatish.

**18.17 — Film kodlari sxemasi.** ✅ **HAL QILINDI → ADR-024** (2026-07-21, interaktiv PO sessiyasi). Reel funnel
kodlari: **o'zgaruvchan uzunlik (min 3 xona, o'sib boradi, 80% da), sof tasodifiy, boshlang'ich nolsiz**. **Har
platforma alohida kod** (attribution) — 6 platforma: `direct`/`instagram`/`tiktok`/`youtube`/`telegram`/`facebook`;
`direct` = ilovada ko'rinadigan kanonik kod. Custom kod (TITANIK) **kamida 1 harf** shart (auto raqamli fazodan
ajratilgan). Mavjud ~9277 kod **qaytadan generatsiya**. Matematik: 100k film × 6 = 600k kod → ≤6 xona, cheksiz o'sadi.
*Ochadi:* yangi `content_codes` jadval (global unique) + mint xizmati + ~12 downstream qayta bog'lash.

**18.16 — `/start` onboarding + login-kod himoyasi.** ✅ **HAL QILINDI → ADR-022** (2026-07-20, product-council).
**Uch segment:** sovuq (kinoteatr tanishtiruvi + Mini App + kanal-gate konteksti) · qaytgan (qisqa, davom ettirish) ·
admin (+ `/getme` qatori). Rad etildi: bitta ekran (A), minimal patch (C), kechiktirish (D).
**Xavfsizlik (majlis paytida topilgan jonli blocker):** `/start <CODE>` login kodni tasdiqsiz claim qilardi va
`/auth/generate-code` autentifikatsiyasiz — bir bosishlik hisob-o'g'irlash zanjiri. Qaror: login kod **faqat**
terilgan `/login <CODE>` orqali **va** qurilma kontekstli tasdiq oynasi bilan. `/start` faqat promo qoladi.

**18.18 — Web identifikatsiya (Telegram Login Widget).** ✅ **HAL QILINDI → ADR-025** (2026-07-28, product-council).
Kontekst: `FREE_PUBLIC` default tufayli sayt hozir **anonim** ishlaydi (isbot: auth'siz `POST /v1/ticket` → 200 +
playUrl). `channel_gated` default bo'lgach web viewer identity talab qiladi, web'da esa uni tanish yo'li yo'q edi.
**Telegram'da OAuth 2.0 yo'q** — Login Widget bot token bilan imzolangan payload beradi. **PO A ni tanladi**
(Login Widget), kengash tavsiyasi C edi (Mini App'ga yo'naltirish, arxitektura 9/10 va yagona "qabul qilinadi"
xavfsizlik bahosi). Sabab: sayt **tomosha yuzasi** bo'lib qolishi mahsulot pozitsiyasi uchun muhim.
**6 shart majburiy** (security shartli vetosini ochadi): alohida `SHA256` verifier (fallback YO'Q) · `max_age` ≤ 60s ·
replay-kesh · callback rejimi · HttpOnly sessiyaga darhol almashtirish · `/setdomain` faqat `tezkino.bugvector.uz`.
**Ketma-ketlik:** play-proof cookie + `/v1/play` rate-limit → Login Widget → `channel_gated` default. Sabab —
`playUrl` 900 s davomida ko'chiriladi, ya'ni gate bugun ulashishni to'xtatmaydi (faqat o'lchov beradi).
Rad etildi: B (login-kod — ADR-022 yopgan takeover yuzasini funnel tepasiga qaytaradi).

**18.7 (build faollashdi)** → **ADR-018** (2026-07-18, product-council). Payments un-defer: credential-free core HOZIR
(viewer-bound ticket + **play-vaqti viewer-proof**, EntitlementGrant/Transaction, grant logic, gate wiring, Stars
adapter logic). **Yangi VETO'lar:** paid content faqat non-proxy manbalar; grant faqat webhook. Jonli Stars go-live keyin.

---

## 19. Keyingi qadam (holat: 2026-07-20)

**§18 dan 14 ta qaror HAL QILINDI** (18.1·2·3·4·6·7·8·9·11·12·13·14·15·16 → ADR-010/011/013/014/015/016/017/018/020/021/022)
va **qurilgan** — entitlement gate, promo domeni, channel-gate, payments core, For-You rail, upsell.

**Ochiq qolgani atigi 2 ta:** §18.5 (film-ochilish UX) · §18.10 (eksklyuziv oyna). Ikkalasi ham endi
voronka raqamlarini kutadi — ADR-021 o'lchovi ishga tushgach dalil bilan hal qilinadi.

**Kontent qatlamlari (18.14 → ADR-020, 2026-07-20):** bepul = proxy · pullik = Telegram storage.
Ikkala qatlam ham **jonli tekshirilgan** (proxy → 302; storage → 206 + seek) va A1 ko'prik **ulangan**
(9276 title `is_watchable`). Qolgan ish: legacy Node proxy dekomissiyasi → qatlamlashni qo'llash
(hozir hammasi `free_public`) → pullik qatlam uchun curated ingest.

**Ochiq qolgan 3 ta PO qarori** (`/product-council` orqali):
- **18.5 — film ochilishi UX** (tavsiya: (b) preview → gate)
- **18.6 — analytics yondashuvi** (tavsiya: (b) tashqi + minimal ichki funnel)
- **18.10 — eksklyuziv oyna** (tavsiya: ixtiyoriy per-film)

Shuningdek **narx/free-limit modeli** (18.4 config-driven qiymatlari) — payments go-live blokeri (d).

> ⚠️ **Daromad hali yoqilmagan.** Payments kodi tayyor, lekin 4 blocker ochiq (ADR-018 · `docs/DEPLOYMENT.md`):
> play-proof cookie · legacy Node proxy dekomissiyasi · jonli bot+Stars · narx modeli. Ikkitasi (birinchi)
> engineering ishi, ikkitasi PO qarori.

Bu hujjat — **biznes arxitekturasini muzlatish** uchun asos. Texnik qarorlar (§17) shu oqimga tayanadi.
