# Sprint 1 Backlog — Task 1: `core/` ajratish chegarasi

**Sana:** 2026-07-16 · **Sprint:** 1 · **Backlog egasi:** program-manager · **Bog'liq ADR:** `docs/adr/ADR-002-core-extraction-boundary.md` (Holat: **Accepted** — APPROVED WITH NOTES)

## Sprint 1 doirasi (product-owner tasdiqlagan, 2026-07-16)

- **Core IN (3 JTBD):** tez topish (qidiruv/janr/yil/numeric-kod) · darhol tomosha (dublyaj, 480p–4K, reklamasiz) · davom ettirish (resume + favorites).
- **Core OUT:** download, subscription/payments/premium, TV-specific, recommendation, reyting/izoh.
- **Invariant:** `core/` to'lovni bilmaydi; yagona seam — `CanWatch(movie)`.
- **Sprint 1 KPI (spec, Bo'lim 7):** `core/` legacy'dan ajraldi, aiogram-mustaqil, import testi yashil.

Task 1 — "core extraction boundary" — **kod emas, analiz**: legacy manbadan `core/` chegarasini aniqlash. Deliverable zanjiri (ADR-002, "Tahlil rejasi"): Boundary Map → Dependency Graph → Import Graph → Risk Analysis → Review → ADR-002 (Accepted) → Implementation Plan → Extraction.

## Holat (2026-07-16, yangilangan)

- **1.0–1.6 = DONE.** 1.1–1.4 (4 artefakt + evidence layer, 82 verdikt / 161 dalil 100% tekshirilgan) → `docs/architecture/core-extraction/`; 1.5 Review = **APPROVED WITH NOTES** (`review-1.5.md`, 5 high → remediatsiya); 1.6 ADR-002 = **Accepted**.
- **1.7 = DONE** (plan: `docs/superpowers/plans/2026-07-16-tezkino-core-extraction.md`). **1.8 = DONE** — `core/` paketi ajratildi (9 IN jadval, ozg'in User, net-new favorites/resume, audit-decoupled find/watch queries, alembic baseline). Gate'lar yashil: 25 pytest · import-purity · metadata-equality · ruff · mypy. Platform reconciliation — keyingi ish.
- **ADR-003 (2026-07-16):** 3 dizayn-qarori qotirildi (core `MetaData`, entitlement API-layer `EntitlementService`, `users` core-owned; Preferences OUT). 1.7 rejasiga **platform reconciliation** kiradi: `platform` lokal `User` dedup + `WatchProgress` retire + `auth_version` ko'chirish + FK re-point (`core.users.telegram_id`).
- Ochiq DoR sharti (write-scope) hal qilindi: analiz artefaktlari `docs/architecture/core-extraction/README.md` bo'yicha Chief Architect/orchestrator yozadi/commit qiladi (backend read-only tayyorlaydi).

_(Quyidagi jadval — dastlabki reja; qator-holatlar tarixiy.)_

## Dependency graph

```
1.0 Legacy manba acquisition (Owner)
      │
1.1 Boundary Map (backend)
      │
      ├──► 1.2 Dependency Graph (backend)  ─┐
      └──► 1.3 Import Graph (backend)       ─┤  (1.2, 1.3 parallel — ikkalasi ham 1.1'ga tayanadi, bir-biriga bog'liq emas)
                                              ▼
                                     1.4 Risk Analysis (backend)
                                              │
                                     1.5 Review (reviewer)
                                              │
                                     1.6 ADR-002 → Accepted (Chief Architect)
                                              │
                                     1.7 Implementation Plan (Chief Architect)
                                              │
                                     1.8 Extraction + import test (backend) → to'liq pipeline (Verification/Review/Integration)
```

## Backlog jadvali

| # | Task | Ta'rif | Egasi | Bog'liqlik | Chiqish artefakti | Holat |
|---|---|---|---|---|---|---|
| 1.0 | Legacy manba acquisition | `menarzullayev/tezkino-legacy` (private GitHub) diskka klonlash yoki agentga o'qish huquqi ochish | **Owner** (@menarzullayev) — 9 agent tarkibida emas: private repo credential kerak, agentlar sir/kredensial ishlatmaydi (`CONSTITUTION.md` §7) | — | Legacy kod diskda: `/home/nsn/Telegram/tezkino-legacy` (branch `master`, reference-only sibling) | **DONE** (2026-07-16) |
| 1.1 | Boundary Map | Legacy modul/entity → IN/OUT tasnif jadvali, 3 JTBD langari bo'yicha (ADR-002 asosida) | backend | 1.0 | `docs/architecture/core-extraction/boundary-map.md` | **READY** |
| 1.2 | Dependency Graph | IN deb belgilangan domenlar orasidagi bog'liqlik (masalan: stream-resolution → content, progress → user+content) | backend | 1.1 | `docs/architecture/core-extraction/dependency-graph.md` | Blocked (1.1 kutilmoqda) |
| 1.3 | Import Graph | Legacy'da aiogram/FastAPI importlari qayerda; IN-nomzod modullar toza-emasmi (ADR-001 majburiyati) | backend | 1.1 | `docs/architecture/core-extraction/import-graph.md` | Blocked (1.1 kutilmoqda) |
| 1.4 | Risk Analysis | Ajratishda qaysi bog'liqlik uziladi, migratsiya riski, reversibility (`CONSTITUTION.md` §4). HMAC/`CanWatch` ochiq savoli bo'yicha security+streaming input kerak bo'lishi mumkin | backend (security/streaming maslahat bilan) | 1.2, 1.3 | `docs/architecture/core-extraction/risk-analysis.md` | Blocked (1.2, 1.3 kutilmoqda) |
| 1.5 | Review (4 artefakt) | To'liqlik, ziddiyat, ADR-002 "Ochiq savollar"ga javob berilganmi tekshiruvi | reviewer | 1.4 | Review verdikti (APPROVED / CHANGES REQUESTED / BLOCKED) | Blocked (1.4 kutilmoqda) |
| 1.6 | ADR-002 → Accepted | Ochiq savollarni yopib, ADR-002 holatini Draft→Accepted qilish | **Chief Architect** (9 agent tarkibida emas — ADR yozish/qarorlash spec ierarxiyasida Chief Architect zimmasida, Bo'lim 1) | 1.5 = APPROVED | `docs/adr/ADR-002-core-extraction-boundary.md` (Holat: Accepted) | Blocked (1.5 kutilmoqda) |
| 1.7 | Implementation Plan | ADR-002 asosida `core/` ga ko'chirish rejasi — fayl-fayl mapping, tartib, test strategiyasi | **Chief Architect** (writing-plans; backend bilan hamkorlikda) | 1.6 | `docs/superpowers/plans/2026-07-XX-tezkino-core-extraction-plan.md` | Blocked (1.6 kutilmoqda) |
| 1.8 | Extraction | Legacy'dan `core/` ga model+query+schema+config ko'chirish; import-mustaqillik testi (aiogram'siz yuklanadi) | backend | 1.7 | `core/` kodi + import test + to'liq pipeline (Verification/Review/Integration/Knowledge Update) | Blocked (1.7 kutilmoqda) |

**Eslatma (agent-matrix nuance):** 1.1–1.4 chiqish artefaktlari `docs/architecture/` ostida — bu yo'l hozircha bo'sh va rasmiy yozish huquqi matritsada faqat program-manager (`⚠️ faqat backlog/docs`) va Chief Architectga tegishli. backend bu tahlillarni **tayyorlaydi** (domen bilimi kerak — model/query/schema), lekin fayl commit'i Chief Architect/PM orqali yoki backend'ga vaqtinchalik shu yo'lga yozish huquqi kengaytirilib amalga oshirilishi kerak. Bu Task 1.1 boshlanishidan oldin Chief Architect hal qilishi kerak bo'lgan kichik ochiq masala — blocker emas, lekin DoR'ga qo'shimcha shart sifatida qayd etiladi.

## Legacy manba xaritasi (Task 1.0 natijasi, 2026-07-16 tasdiqlangan)

- **Yo'l:** `/home/nsn/Telegram/tezkino-legacy` (branch `master`, private repo klonlandi, reference-only sibling — monorepo ichida emas).
- **OLTIN (IN-nomzod, Boundary Map skanlaydi):** `app/core/` (constants, schemas, security, cache, exceptions, tasks), `app/db/` (models/, queries/), `app/config/` (settings).
- **STUB/transport (referensiya, ko'chirilmaydi):** `app/handlers/` (admin+users, aiogram), `app/bot/` (dispatcher), `app/keyboards/`, `app/states/`, `app/middlewares/`.
- **Migratsiyalar:** `alembic/` (alohida ko'rib chiqiladi — Risk Analysis, CONSTITUTION §4 "har migration reversible").

## Definition of Ready — Task 1.1 (birinchi amaliy sub-task)

| Shart | Holat |
|---|---|
| ADR/interface contract bor? | ✅ ADR-002 mavjud (Draft, provisional qaror + aniq tahlil rejasi — Boundary Map shu Draft'ni to'ldiradi) |
| Product-owner tasdiqlagan langar (3 JTBD)? | ✅ 2026-07-16 tasdiqlangan |
| Dependency (1.0) tugadi? | ✅ **Ha** — legacy manba `/home/nsn/Telegram/tezkino-legacy` da tasdiqlandi (`app/core/`, `app/db/`, `app/config/`, `app/handlers/`, `alembic/` mavjud, `git log` — branch `master`) |
| Egasi/write-scope aniqmi? | ⚠️ Qisman — pastdagi ochiq masala (backend write-scope `docs/architecture/core-extraction/` uchun) |

**Verdikt: READY.**

Root blocker (Task 1.0) yopildi — ADR-002'dagi "Precondition (BLOCKER)" bandi endi haqiqatga mos emas (Chief Architect ADR-002'ni shu holatga moslashi tavsiya etiladi, program-manager ADR yozmaydi). Task 1.1 boshlanishi mumkin, quyidagi bitta ochiq masala bilan.

### Ochiq DoR sharti (blocker emas, lekin Task 1.1 boshlanishidan oldin hal qilinishi kerak)
`docs/architecture/core-extraction/` yo'li hali mavjud emas va agent-matrix bo'yicha backend'ning rasmiy write-scope'i faqat `core/`, `api/` (kelajakdagi monorepo papkalar). Chief Architect birini tanlashi kerak: (a) backend'ga shu tahlil-yo'liga vaqtinchalik yozish ruxsati, yoki (b) backend tayyorlaydi/PM yoki Chief Architect commit qiladi. Bu texnik/protsess masala — backend skanlashni hoziroq boshlashi mumkin, faqat fayl yozishdan oldin hal bo'lsin.

### Task 1.1 brief — backend agentga

- **Skanlanadigan manba:** `/home/nsn/Telegram/tezkino-legacy/app/core/`, `/home/nsn/Telegram/tezkino-legacy/app/db/`, `/home/nsn/Telegram/tezkino-legacy/app/config/` (OLTIN nomzodlar). Qiyoslash uchun `app/handlers/`, `app/bot/`, `app/keyboards/`, `app/states/`, `app/middlewares/` (STUB — nima IN'ga import qilinayotganini ko'rish uchun ko'rib chiqiladi, lekin ko'chirilmaydi).
- **Tasnif mezoni:** har modul/entity uchun 3 JTBD langari (tez topish / darhol tomosha / davom ettirish) + Sprint 1 non-goal ro'yxati (`docs/adr/ADR-002-core-extraction-boundary.md`, `PRODUCT.md`) asosida IN yoki OUT belgilash.
- **Diqqat nuqtalari (ADR-002 "Ochiq savollar"):** `app/core/security.py` (HMAC signed-ticket — core qoidami yoki stream-proxy mexanizmi?), entitlement/`CanWatch` seam qayerda ko'rinadi (`app/db/queries/payment_queries.py`, `rating_queries.py` — OUT bo'lishi kutiladi), numeric-code lookup (domen kalitimi yoki faqat ingest artefaktimi).
- **Chiqish artefakti:** `docs/architecture/core-extraction/boundary-map.md` — jadval: legacy fayl/modul → IN/OUT → sabab (JTBD yoki non-goal havolasi bilan).
- **Pipeline:** bu analiz hujjati (kod emas) — lekin standart pipeline hali amal qiladi: Output Contract (jadval to'liq, har band asoslangan) → Review (1.5, reviewer) → Knowledge Update.

## Sprint Value diqqat (oldindan ogohlantirish)

Task 1 to'liq analiz — foydalanuvchiga ko'rinadigan qiymat yo'q (Sprint 0'ga o'xshab enabler). Spec KPI jadvali (Bo'lim 7) buni tasdiqlaydi: real foydalanuvchi natijasi Sprint 2'da (`GET /content/{numeric_id}` ishlaydi). Agar Sprint 1 shu tarzda (faqat 1.0–1.7 analiz) yopilsa, Sprint Value Question javobi zaif bo'ladi. **Tavsiya:** Sprint 1 doirasiga 1.8 (Extraction, real `core/` kodi + import testi yashil) kiritilishi shart — aks holda ikkinchi ketma-ket "enabler-only" sprint bo'ladi, bu metodologiyaning o'z ogohlantirishiga zid.

## Yagona keyingi harakat

Chief Architect backend agentga Task 1.1 (Boundary Map) brief'ini topshiradi (yuqorida) — write-scope masalasi hal qilingach, backend `/home/nsn/Telegram/tezkino-legacy/app/{core,db,config}` skanini boshlaydi.
