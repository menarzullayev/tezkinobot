# ADR-002: core/ ajratish chegarasi (extraction boundary)

**Sana:** 2026-07-16 · **Holat:** Accepted (review 1.5 — APPROVED WITH NOTES) · **Kengaytma:** ADR-003 (Metadata/CanWatch/users qarorlari; `CanWatch` seam superseded)

> **Lifecycle:** Draft → Review → **Accepted** (2026-07-16). 4 boundary artefakti (Boundary Map · Dependency
> Graph · Import Graph · Risk) + evidence layer chiqarildi; review 1.5 CHANGES REQUESTED (5 high) berdi,
> remediatsiyadan keyin **APPROVED WITH NOTES**. Batafsil: `docs/architecture/core-extraction/` + `review-1.5.md`.

## Kontekst
ADR-001 core/ transport'dan mustaqil bo'lishini qaror qildi (*nima uchun*). ADR-002 esa **chegarani**
belgilaydi (*qayerda chiziq*): legacy'dagi qaysi domen mantiqi `core/` ga ko'chadi, qaysi biri tashqarida qoladi.

- **Manba:** `menarzullayev/tezkino-legacy` (GitHub, private) — "FastAPI Kinobot". Spec bo'yicha
  **model + query + schema + config = OLTIN**; handler/admin = STUB. Oltin qism `core/` nomzodi.
- **Iste'molchi:** `platform/` (backend + web + android) o'zgarmasdan `core/` dan foydalanadi (spec, Faza 1).
- **Langar (Sprint 1 scope, product-owner 2026-07-16 tasdiqladi):** 3 JTBD — tez topish · darhol tomosha ·
  davom ettirish (resume+favorites). Non-goal: download, payment, TV, recommendation, reyting/izoh.

## Qaror (tasdiqlangan — review 1.5)
`core/` chegarasi 3 JTBD ga xizmat qiluvchi domen bilan cheklanadi:

- **IN nomzodlar:** katalog/qidiruv modeli (title, genre, year, numeric-code), oqim-hal qilish domeni
  (stream resolution qoidalari), foydalanuvchi progressi (resume + favorites), tegishli Pydantic schema + config.
- **OUT (legacy'da bo'lsa ham ko'chirilmaydi):** download, payment/entitlement domeni, TV-specific,
  recommendation, reyting/izoh.
- **Payment-agnostik invariant:** `core/` to'lovni bilmaydi. Yagona seam — `CanWatch(movie)` (entitlement
  tekshiruvi interfeysi). Kelajakda `Payment → Entitlement → CanWatch` ulanadi; Sprint 1'da default "hamma ko'ra oladi".
- **Import tozaligi (ADR-001 majburiyati):** `core/` aiogram/FastAPI import qilmaydi; import testi Sprint 1 DoD.

## Analiz natijasi (`docs/architecture/core-extraction/`)
4 artefakt + evidence layer (82 verdikt, 161 `file:line` dalil, 100% tekshirilgan): `boundary-map.md`,
`dependency-graph.md`, `import-graph.md`, `risk-analysis.md`. Yakuniy hisob: **IN=7 · SPLIT=20 · OUT=53**.

Review 1.5 tuzatgan va Accepted'ga kirgan asosiy nuqtalar:
- `ContentRating` — media enum EMAS, 1–5 yulduz reyting (o'lik kod) → **OUT**.
- SPLIT decoupling kod-o'zgartirish talab qiladi: audit import-cut, aiogram FSM, to'liq relationship+klass
  strip (`ratings`/`Rating`/`SearchHistory`/`Tag`) + `configure_mappers()` assertion.
- **Metadata klass-define darajasida** — core'ga alohida `MetaData` yoki IN-only klass fayllari (barrel-trim yetarsiz).
- Migration: **enum DROP TYPE** + **FTS funksional GIN indeks** baseline'ga qo'lda + round-trip test (§4).
- **Schema-gap:** favorites + resume-position legacy'da YO'Q → net-new schema.

## Ochiq savollar → 1.7 (Implementation Plan) hal qiladi
Analiz javob berdi: HMAC imzolash `stream-proxy/` mexanizmi (core'da emas); numeric-code find domen kaliti
(`media_queries.get_media_content_by_numeric_id`). Review 1.5 dan qolgan **dizayn-qarorlari** (Accepted, 1.7 da qotiriladi):
- **Metadata strategiyasi** — (A) core `MetaData` yoki (B) IN-only klass fayllari + assertion.
- **`CanWatch` chaqiruvchisi** — core use-case qatlami yoki API-layer port (hozir core'da chaqiruvchi yo'q).
- **`users` jadval egaligi** — core vs `platform/backend`; AuditMixin FK strategiyasi.
- **FTS tsvector tili** — english vs uz/ru, baseline'da hal qilinadi.

## Precondition (hal qilindi ✅ 2026-07-16)
`tezkino-legacy` klonlandi: `/home/nsn/Telegram/tezkino-legacy` (branch `master`, reference-only sibling).
Task 1.0 = DONE, Task 1.1 (Boundary Map) DoR = READY. Boundary analiz shu manba ustida ishlaydi.
(Tarix: dastlab manba diskda yo'q edi — bu ADR va program-manager DoR gate'i buni blocker sifatida ushlagan edi.)

## Oqibatlar
- (+) Kichik, aniq, past-riskli chegara; ajratish bashorat qilinadigan.
- (+) Payment/download kelajakda seam orqali ulanadi — core qayta yozilmaydi (YAGNI hurmat qilinadi).
- (−) Chegarani firm qilishdan oldin legacy klon + 4 artefakt kerak (analiz xarajati).
- (−) Draft davomida `platform/backend` bilan schema mosligi aniqlanmagan — Risk'da baholanadi.
