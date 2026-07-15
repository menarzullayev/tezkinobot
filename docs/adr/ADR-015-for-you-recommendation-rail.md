# ADR-015: "Siz uchun" tavsiya rail'i (V1) — client-side janr-affinity

**Sana:** 2026-07-18 · **Holat:** Accepted

## Kontekst

Gap-analiz + arxitektura xaritalash (4-reader workflow + 3-nomzod baholash) uchta discovery feature'ni
solishtirdi: HLS/ABR (needs-infra — transcoder + segment CDN yo'q, manba'da 0 HLS ladder), subtitle/dub
(needs-infra — 10K film bo'ylab 0 subtitle fayli), va **tavsiya rail'i** (feasible, credential/infra kerak
emas). Tavsiya rail'i eng yuqori qiymat-kuch nisbatiga ega deb tanlandi.

Bu funnel discovery xatti-harakatini o'zgartiradi (nima targ'ib qilinishi = personalizatsiya siyosati) →
`/product-council` PO gate. Kengash: Architecture + Security linzalari parallel subagent; Product/Growth/
Finance/Risk-Legal inline.

**Mavjud signallar (kodda tasdiqlangan):**
- `views_count` — har ticket'da atomik bump (`increment_views_by_custom_code`, `media_queries.py:95`) — global popularity.
- `genre` — to'liq (LLM klassifikatsiya, ~9,277 film) `MediaContent`da + catalog DTO'da.
- Client: `resume.ts` + `favorites.ts` har element uchun `genre` + `content_type` localStorage'da, `telegram_id` bilan namespacelangan (EP-2 N1 fix).
- Server: `/api/me` favorites + resume (core-backed, authed mini-app).
- Rail infra: `ContentRail.tsx` (bo'shda `null`), `SimilarRail.tsx` (janr+tur filtr shabloni), `BrowsePage.tsx` (rail 01–05).

**Ko'rib chiqilgan variantlar (kim tanladi: PO, 2026-07-18):**
1. Rank + joy: (A) **client-side janr-affinity + popularity-sort ichida** ← PO TANLADI · (B) server-side `/api/me/recommendations` · (C) pure popularity (rad — rail-02 nusxasi).
2. Anon + matn: (A) **anon=yashirin + neytral "Siz uchun"** ← PO TANLADI · (B) anon popularity fallback (rad — semantik yolg'on) · (C) explicit "chunki siz X ko'rdingiz" (rad — over-the-shoulder maxfiylik).

**Kengash tang'ligi (PO'ga ochiq ko'rsatildi):** Architecture client-side'ni afzal ko'rdi (0 schema, 1-commit
qaytariladi, anonim qamrovi, core toza); Security server-side'ni (authed identity, tamper-proof). PO
client-side'ni tanladi — B baribir anonim uchun client yo'lni talab qiladi (ikki marta qurish), V1 uchun ortiqcha.

## Qaror

**V1 = client-side janr-affinity tavsiya rail'i.**

- **Rank:** foydalanuvchining top janri (resume + favorite localStorage'dan agregatlanadi) → shu janr ichida
  `sort_by` (rating/popularity) bilan saralangan mavjud public catalog browse query. `SimilarRail` naqshi,
  hisoblangan janr bilan. Backend o'zgarmaydi, schema o'zgarmaydi.
- **Anon/bo'sh signal:** rail umuman ko'rinmaydi (`ContentRail` bo'shda `null`). Popularity "Top/mashhur"
  rail (02) beradi — takror yo'q.
- **Matn:** neytral "Siz uchun" (explicit sabab EMAS — Security maxfiylik tavsiyasi).
- **Joy:** rail-01 (yuqorida, self-hide bo'lgani uchun cold-start'ni buzmaydi).
- **Client integrity (Architecture shartlari):** janr string free-text substring → **normalize** (lowercase,
  ajratuvchida split) shart, aks holda `ilike('%Drama, Triller%')` hech nima topmaydi. Allaqachon
  ko'rilgan/sevimli filmlar rail'dan **filtrlanadi** (o'zini tavsiya qilmaslik).

**SCOPE'DAN TASHQARI:** haqiqiy collaborative filtering — per-user per-title timestamped interaction-event log
yo'q; uni qo'shish core metadata-equality gate'ni (`test_metadata_gate.py`, 9 jadval) buzadi + alohida
migration + dual-store ownership qarori kerak. V1 faqat mavjud `favorites`/`resume`/`views_count`dan oladi.
Server-side `/api/me/recommendations` endpoint — keyingi bosqich (cross-surface izchillik kerak bo'lsa).

## Oqibatlar

**(+)** Personalizatsiya = discovery JTBD ("find") — funnel ichki konversiya (BUSINESS.md §2). Retention loop.
**(+)** 0 schema o'zgarishi, 0 backend, 1-commit qaytariladi (two-way door). Core chegara toza (ADR-003).
**(+)** Anonim brauzerda ham ishlaydi (graceful degrade — rail yashirin). Stream-handle sizmaydi (mavjud public catalog DTO).
**(+)** Credential/infra kerak emas — darhol quriladi.
**(−)** Client-side signal tamperable (localStorage) — lekin yuk-ko'tarmaydi: yomon holat = bo'sh filtr, kod-injection yo'q (axios params URL-encode, SQLAlchemy escape).
**(−)** Cross-device izchillik yo'q (client-side) — server endpoint keyingi bosqichda hal qiladi.
**(−)** Janr free-text substring → normalize shart (aks holda multi-genre string hech nima topmaydi) — implementatsiya diqqati.
**Supersede:** hech narsa. Yangi feature. §18.11 sifatida BUSINESS.md'ga qo'shildi.
