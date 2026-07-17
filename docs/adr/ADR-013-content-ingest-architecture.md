# ADR-013: Content ingest arxitekturasi — Hybrid serving + notice-and-takedown

**Sana:** 2026-07-17 · **Holat:** Accepted (PO `/product-council` orqali, 2026-07-17)

> ADR-012 (catalog↔streaming A1 ko'prik) ochiq qoldirgan **content-ingest** qarorini hal qiladi. Kengash
> (6 linza) → trade-off matritsa → PO `AskUserQuestion` bilan tanladi. `BUSINESS.md §11` (content lifecycle)
> va `§18.9` (legal/takedown) ni konkretlashtiradi.

## Kontekst
Katalog metadata-only edi (streamable content yo'q). AsilMedia crawl (`scripts/crawl_asilmedia.py`,
`data/asilmedia/catalog.json`) **10,347 title** berdi (9,277 stream-URL bilan) — metadata + poster +
**stream-URL** (video Telegram'ga yuklanmagan). PO AsilMedia + Uzmovie bilan shartnomali. Kengash serving
modeli, manba/legal pozitsiyasi va ko'lamni ko'rib chiqdi. Tension: Growth eng keng tez katalog; Finance/Risk
nazorat + xavfsizlik.

## Qaror
**1 — Serving = Hybrid.**
- **Proxy (default):** crawl bergan stream-URL (m3u8/HLS) EntitlementService gate + HMAC ticket ortidan
  proxy/redirect qilinadi. Nol storage, darhol keng katalog. Yangi serving yo'li (MTProto emas).
- **Download (tanlab):** premium / eksklyuziv / pay-per-film kontenti Telegram base kanalga yuklanadi →
  mavjud MTProto `/v1/play` (to'liq nazorat, manbadan mustaqil).
- Content modeliga `source_type` (proxy | telegram | youtube_embed) + `stream_url` qo'shiladi; A1 ko'prik
  (`is_watchable`/`watch_id`) shu source'lardan birini yechadi.

**2 — Manba / legal pozitsiya.** Launch: **AsilMedia + Uzmovie** (litsenziyalangan, shartnoma) + **YouTube
EMBED** (faqat embed/iframe — video YUKLANMAYDI, ToS xavfsiz). Ochiq kino saytlar — keyinroq (legal ko'rib
chiqishdan keyin). *Faraz:* AsilMedia/Uzmovie shartnomasi stream-proxy'ga ruxsat beradi (PO tasdig'i).

**3 — Legal himoya = notice-and-takedown (§18.9 hal).** Har filmda **shikoyat / mualliflik-huquqi knopkasi**
(bot + mini-app). Shikoyat tushganda → adminlar ko'rib chiqadi → `set_published(false)` (yashirish) yoki
`delete` (o'chirish), audit bilan. Bu safe-harbor mexanizmi — avtomatik keng ingest'ning legal xavfsizlik
klapani.

**4 — Ko'lam = to'liq avtomatik.** Barcha 10,347 title avto-ingest + avto-publish (crawl → transform →
register). Notice-and-takedown sifat/legal nazoratini *reaktiv* qiladi (proaktiv curation o'rniga).

## Oqibatlar
**(+)** 10K film tez jonli (proxy, nol storage); premium uchun download nazorati; takedown = legal klapan;
mavjud gate/ticket/A1 qayta ishlatiladi.

**(+) Ochiladi (qurish):** `source_type`/`stream_url` content-model + migratsiya · proxy streaming endpoint
(gate+ticket ortida, m3u8 redirect/proxy) · ingest transformer (`catalog.json` → MediaContent + watchable
link, auto-publish) · complaint model + bot/mini-app knopka + admin review · YouTube embed serving turi ·
premium download yo'li.

**(−)** Proxy manba uptime/URL'iga bog'liq (URL'lar o'zgarishi mumkin — re-crawl kerak) · shartnoma
stream-proxy'ga ruxsat berishi SHART · complaint/moderatsiya ops yuki · avto-publish 10K tekshirilmagan yozuv
(dublikat/sifat reaktiv boshqariladi) · ikki serving yo'li (proxy + telegram) + embed.

**(−) Legal eslatma:** bu litsenziyalangan-manba + takedown modeli (agregator). AsilMedia/Uzmovie shartnoma
shartlari (re-host vs proxy, hudud) PO javobgarligida; YouTube = faqat embed. Ochiq-sayt manbasi tasdiqlanmagan.

## Keyingi qadam (bosqichma-bosqich build)
1. **Faza 1 (launch content):** `source_type`/`stream_url` model+migratsiya → proxy streaming endpoint (gate) →
   ingest transformer (`catalog.json` → auto-register+publish). 10K film proxy orqali jonli.
2. **Faza 2 (legal):** complaint knopka (bot/mini-app) + complaint model + admin review/takedown.
3. **Faza 3:** premium download yo'li + YouTube embed turi.
