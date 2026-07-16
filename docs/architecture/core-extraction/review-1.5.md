## Task 1.5 — Core-extraction tahlili review yozuvi

**Yakuniy verdikt: APPROVED WITH NOTES** (re-review, 2026-07-16). Boshlang'ich verdikt **CHANGES REQUESTED** (5 high) edi; remediatsiyadan keyin 5 must-fix + 2 residual PARTIAL hal qilindi va mustaqil recheck + mexanik grep bilan tasdiqlandi. Notes = ADR-002/1.7 uchun ochiq dizayn-qarorlari (blocker emas). Quyida boshlang'ich topilmalar tarixi saqlangan.

**Reviewer:** reviewer agent · **Sana:** 2026-07-16 · **Ko'lam:** docs/architecture/core-extraction/ (boundary-map, dependency-graph, import-graph, risk-analysis) — kod emas, hujjat/arxitektura reviewi. Barcha da'volar legacy manba (`/home/nsn/Telegram/tezkino-legacy`) bo'yicha mustaqil tekshirildi.

### Umumiy baho
Tahlil kuchli va dalilga boy: 82 ta IN/OUT/SPLIT verdikt, `Dalil (file:line)` ustuni, dependency/import graf va risk tahlili Sprint 1 JTBD (find/watch/resume+favorites, payment-agnostic) ko'lamiga to'g'ri yo'naltirilgan. Boundary tezisi va JTBD scoping asosli — fundamental nuqson yo'q, shu bois BLOCKED emas. Biroq 5 ta high topilma haqiqiy tahliliy xato (analiz fazasining kutilgan chiqishi emas): ular tuzatilmasa, hujjatni so'zma-so'z bajargan extractor core ga rating non-goal enum tortadi, `configure_mappers()` xatosiga uchraydi, metadata himoyasiga yolg'on ishonch bilan tayanadi, qaytmas (non-reversible) baseline migratsiya chiqaradi va find qidiruvini jimgina sekinlashtiradi.

Ma'lum va hujjatlashtirilgan narsalar (favorites/resume schema-gap, SPLIT decoupling ishi) analiz fazasining kutilgan natijasi sifatida qabul qilindi — review'ni bular uchun tushirmadim.

### Must-fix (surviving high — hammasi tasdiqlangan)

1. **ContentRating IN xato tasnifi (scope + dalil).** `enums.py` SPLIT qatori ContentRating'ni IN media enum'lariga kiritadi, lekin u 1-5 YULDUZ user-rating enum'i (enums.py:137, ONE_STAR..FIVE_STARS, "Kontent reytingi uchun Enum") — Sprint 1 rating non-goal. Butun `app/` bo'yicha grep faqat o'z ta'rifini qaytaradi: 0 iste'molchi, dead code. Qator dalili `enums.py:149` esa `class PaymentStatus` (OUT enum) ni ko'rsatadi — anchor ham noto'g'ri. **Fix:** ContentRating OUT rating klasteriga; IN faqat MediaContentType + MovieFileType.

2. **To'liq bo'lmagan relationship-strip → runtime xato.** Model-trim tavsifi MediaContent uchun faqat tags + search_history ni sanaydi, `ratings` (media.py:58 → OUT Rating) ni tashlab ketadi, hamda Rating/SearchHistory/Tag klasslari aynan media.py ichida ta'riflanganini (:200/:153/:245) va fizik olib tashlanishi kerakligini aytmaydi. User uchun audit_logs/ratings/user_activities/preferences tushib qolgan. `selectinload(ratings)` (media_queries.py:207) ham sanovda yo'q. So'zma-so'z bajarilsa osilgan back_populates qoladi va birinchi query'da `configure_mappers()` `InvalidRequestError` beradi. **Fix:** to'liq OUT strip to'plamini sanash + import-purity testida `configure_mappers()` assert.

3. **Metadata mexanizmi noto'g'ri joylashtirilgan (yolg'on ishonch).** Alembic remedy OUT-jadval oqishini barrel/env.py import tartibiga bog'laydi. Aslida `Base` yagona DeclarativeBase (base.py:10), va `Base.metadata` model klassi TA'RIFLANGANDA to'ladi, `__all__` re-export'ga bog'liq emas. `models/__init__.py:11` media.py'ni import qilib Rating/SearchHistory/Tag klass tanalarini ijro etadi va jadvallarni ro'yxatga oladi — barrel trim hech narsani o'zgartirmaydi. Tavsif zarur-lekin-yetarsiz. **Fix:** core'ga alohida DeclarativeBase/MetaData berish yoki core model fayllarida faqat IN klasslar va nol OUT relationship string, so'ng `set(core Base.metadata.tables) == IN set` assert. env.py sekvensini "fix" dan "downstream check" ga tushirish.

4. **Migratsiya qaytmas — reversibility LOW noto'g'ri baholangan (CONSTITUTION §4).** Risk §3 mavjud reversibility'ni sog'lom/LOW deb baholaydi, lekin `f23365a5d4a8_initial_data.py` `downgrade()` da 0 ta `DROP TYPE` (faqat drop_table/drop_index). Media enum'lar `create_type=False` (media.py:37,46,188,236) — CREATE TYPE migratsiya zimmasida; mos DROP TYPE bo'lmasa downgrade'dan keyin enum turlari qoladi va qayta upgrade "type already exists" bilan yiqiladi. Round-trip reversibility buzilgan. **Fix:** HIGH ga ko'tarish; IN baseline downgrade()'da `sa.Enum(...).drop()`; DoD ga upgrade→downgrade→upgrade testi.

5. **FTS funksional indeks reproduksiya qilinmagan (migration-completeness).** Find title qidiruvi non-jadval funksional GIN indeksga tayanadi: `ix_mediacontent_fts = to_tsvector('pg_catalog.english', title || ' ' || description)` (migratsiya :198). Autogenerate ekspression/funksional indekslarni EMIT qilmaydi — trimmed metadata'dan generatsiya qilingan baseline'da FTS jimgina seq-scan'ga tushadi (correctness saqlanadi, performance yiqiladi). Indeks tili qattiq 'english', query esa `fts_lang` uzatadi va SUPPORTED_LANGUAGES uz/ru ni o'z ichiga oladi — nomuvofiqlik. **Fix:** IN baseline'da FTS funksional GIN indeksni qo'lda yozish talabi + tsvector til konfiguratsiyasini hal qilish.

### Nice-to-have (medium/low — tasdiqlangan, blocker emas)
- ContentRating/ratings bo'yicha ikkita MEDIUM (contentrating-in-vs-rating-nongoal, mediacontent-ratings-relationship-not-stripped) — yuqoridagi HIGH'lar bilan bir ildiz; cross-ref sifatida saqlansin.
- user_crud coupling'ni qayta ramkalash: asosiy qiyinchilik add_user ichidagi UserPreferences upsert (:94-103) + settings, StorageKey esa OUT anonymize yo'lida lokal.
- CanWatch port'ining core ichida chaqiruvchisi yo'q — enforcement joyini (core use-case yoki API port) ADR-002'da hal qilish.
- users jadval egaligini O'rta → High: AuditMixin FK'lari (base.py:29-30) uni strukturaviy umumiy o'q qiladi.
- create_type=False → baseline CREATE TYPE/DROP TYPE ni aniq egallashi.
- Sanoq nomuvofiqliklari: '24 jadval' → 26; tally 80 vs 82 qator; ochilmagan direktoriyalar uchun blanket-OUT qatorlar.
- aiogram StorageKey edge'ni "modul import" emas, "funksiya-ichi lazy, OUT yo'lda" deb moslashtirish; audit cut import-graf darajasida.

### Verification holati
Bu docs review — `pytest`/`ruff`/`mypy` qo'llanmaydi. Legacy dalillar to'g'ridan-to'g'ri tekshirildi (enums.py, media.py, base.py, user_crud_queries.py, migratsiya, models/__init__.py). Barcha 5 high tasdiqlandi.

### Xulosa
Boshlang'ich (pastda saqlangan): 5 high tuzatilishi shart edi.

### Re-review (yakuniy) — 2026-07-16

Remediatsiya: **16 edit** (`boundary-map.md`, `risk-analysis.md`, `dependency-graph.md`) — 5 must-fix + 2 residual PARTIAL (`user.py` strip'ga `search_history`; risk §2 jadval ContentRating IN olib tashlash; dependency-graph barrel→klass-define). Mustaqil recheck: 4/5 dastlab RESOLVED, 2 PARTIAL keyin yopildi. Mexanik grep tasdiqladi: ContentRating-IN qoldig'i yo'q · `search_history` 4 joyda · eski metadata-framing yo'q · reversibility-LOW qoldig'i yo'q.

**Verdikt: APPROVED WITH NOTES** → ADR-002 Accepted (1.6) ga ruxsat.

**Notes (ADR-002/1.7 dizayn-qarorlari, blocker emas):**
1. Metadata strategiyasi — (A) core'ga alohida `MetaData` yoki (B) IN-only klass fayllari + `assert core metadata == IN-set`.
2. `CanWatch` chaqiruvchisi — core yupqa use-case qatlami yoki API-layer port (hozir core'da chaqiruvchi yo'q).
3. `users` jadval egaligi (core vs `platform/backend`) + AuditMixin FK strategiyasi.
4. FTS tsvector tili (english vs uz/ru) — baseline'da hal qilinadi.
