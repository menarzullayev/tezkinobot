# ADR-007: Catalog search — case-insensitive substring (ILIKE), supersedes Postgres FTS

**Sana:** 2026-07-17 · **Holat:** Accepted · **Manba:** exhaustive-audit AUD-F (dev/prod qidiruv divergensiyasi) · **Tuzatadi:** ADR-005 FTS yondashuvi

## Kontekst
`search_media_content_by_title` dialektga qarab **turli semantika** ishlatardi:
- **Postgres (prod):** `to_tsvector @@ plainto_tsquery` — stemmed, **to'liq-so'z** (substring emas).
- **SQLite (dev):** `ILIKE '%q%'` — **substring**.

Natija: bir query, backendga qarab turli natija. `'aven'` → `'Avengers'`ni **dev topadi, prod topmaydi**
(plainto_tsquery prefix bermaydi; 'aven' ≠ lexeme 'aveng'). Testlar to'liq so'z ishlatgani uchun bu yashirin edi.

Film **sarlavhasi** qidiruvi uchun foydalanuvchi qisman nom yozadi ("aven" → "Avengers") — **substring** intuitiv;
FTS'ning stemmed whole-word semantikasi bu use-case uchun noto'g'ri vosita.

## Qaror
**Barcha dialektlarda case-insensitive substring (`ILIKE '%q%'`)** — `title` YOKI `coalesce(description,'')` bo'yicha.
Bitta algoritm → dev/prod **izchil**. Postgres FTS (`to_tsvector` GIN indeks) **olib tashlanadi** (o'lik + divergent).

### Nega trigram indeks baseline'da EMAS (YAGNI + deploy-risk)
Katta katalogda `ILIKE '%q%'` seq-scan bo'ladi. `pg_trgm` GIN indeksi (`gin(title gin_trgm_ops)`) buni tezlashtiradi,
LEKIN `CREATE EXTENSION pg_trgm` — deploy bog'liqligi (ba'zi managed PG cheklaydi). Katalog hozir **bo'sh, caller yo'q**
→ perf shoshilinch emas (YAGNI). Shuning uchun:
- **Hozir:** substring ILIKE (izchil, ekstensiyasiz).
- **Keyin (katalog to'lganda / perf kerak bo'lganda):** opt-in `pg_trgm` trigram GIN indeksi (alohida migratsiya, DBA ekstensiyani yoqadi). Backlog: PERF-search.

## Oqibatlar
- (+) Qidiruv dev = prod (izchil), intuitiv substring UX.
- (+) Kod soddalashdi: dialekt-branch, `to_tsvector`, funksional GIN indeks olib tashlandi.
- (+) Yangi deploy-bog'liqlik yo'q (ekstensiyasiz).
- (−) Katta katalogda ILIKE seq-scan (hozir bo'sh; opt-in trigram indeks bilan hal qilinadi — hujjatlangan).
- ADR-005 (FTS layering) qismi bekor; enum/COALESCE darslari (lessons-learned) kuchda qoladi.
