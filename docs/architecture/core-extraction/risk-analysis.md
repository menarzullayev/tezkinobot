# Risk Analysis — core/ ajratish xavflari

Manba: yakuniy Boundary Map (9 adversarial e'tirozdan keyin) + dependency/import inventarizatsiya. Langar: `core/` faqat **find / watch / resume / favorites** JTBD'ga xizmat qiladi, `aiogram`/`fastapi` import qilmaydi (ADR-001), to'lovni bilmaydi (entitlement API-layer'da — ADR-003). Hisob: **IN = 7 · SPLIT = 20 · OUT = 53**.

> **ADR-003 (2026-07-16) — quyidagi 'A/B', 'CanWatch' va 'users egaligi' bandlarini yangilaydi:** Metadata = **A** (core o'z `MetaData`'si + shartsiz strip + assertion); entitlement = **API-layer** (`EntitlementService`, core'da port yo'q); `users` **core-owned** (platform reconciliation kerak).

Bu hujjat SPLIT'ni "toza lift" deb hisoblamaydi: har bir SPLIT modul ichida kesiladigan bog'liqlik bor. Xavflar eng yuqoridan pastga tartiblangan.

---

## 1. Nima sinadi — cross-boundary kesiklar (extraction blast radius)

`core/` ni tortib chiqarganda quyidagi import qirralari uziladi. Har biri kesilmasa, `core/` OUT modul yoki `aiogram`'ni import qilib qoladi (ADR-001 buziladi) yoki `Base.metadata`'ga OUT jadval sudraydi.

### 1.1 Audit dependency-leak (eng keng radiusli kesik)
Zanjir: `db/utils/query_utils.handle_query_exception` → `db/queries/audit_queries.add_audit_log_independent` → `models/system.AuditLog` (OUT).

Bu bitta zanjir 4 modulni "toza IN" holatidan tushirdi:
- `media_queries.py` — har bir o'qish yo'lining (`get_by_numeric_id`, `custom_code`, FTS/ILIKE search) `except` bloki audit'ga tegadi.
- `episode_queries.py` — `get_episode` / `get_all_episodes_for_series`.
- `media_file_queries.py` — `get_media_files_for_content` (watch stream manbai).
- `query_utils.get_object_or_none` — o'zi audit error-path chaqiradi.

**Nima sinadi:** agar `except` bloklar qayta yozilmasa, `core/`'dagi har bir find/watch o'qishi `models/system` (OUT) va `audit_queries` (OUT) ni tranzitiv import qiladi. Bu `Base.metadata`'ga `audit_logs` jadvalini olib keladi va `core/` mustaqilligini buzadi.

### 1.2 aiogram FSM leak — `user_crud_queries.py`
Import qirralari: `aiogram.fsm.storage.base.StorageKey` + `app.db.fsm_storage` (OUT) + `app.db.session`.

**Nima sinadi:** `user_crud_queries` GDPR delete/anonymize yo'lida FSM reset qiladi (`StorageKey` orqali). Bu `core/`'ga `aiogram` importini bevosita olib kiradi — ADR-001'ning to'g'ridan-to'g'ri buzilishi. Identity CRUD (add/upsert/get by telegram_id) FSM plumbing'dan ajratilmasa, resume/favorites uchun kerakli identity qatlamini transportsiz ololmaymiz.

### 1.3 god-config leak — `config/settings.py`
`settings` singleton core config (DB pool/URL, pagination, i18n, timezone, cache) bilan transport config (bot token, webhook, admin IDs, broadcast, Sentry) ni bitta Pydantic `BaseSettings` object'da aralashtiradi. `db/session.py` (IN), `constants/general.py` bilan bog'liq find yo'llari — hammasi shu god-object'ni import qiladi.

**Nima sinadi:** `core/` to'liq `settings`'ni import qilsa, bot token / webhook / Sentry DSN majburiy env-var sifatida talab qilinadi — `core/` ni transport'siz test qilish yoki API'da qayta ishlatish imkonsiz bo'ladi.

### 1.4 FastAPI konvert leak — `schemas/_base.py`
`CustomBaseModel` (ORM mode) + Pagination/Filter IN, lekin bir faylda `BaseResponse`/`ErrorResponse`/`ApiErrorDetail` (FastAPI error-shape javob konvertlari) yashaydi.

**Nima sinadi:** ajratilmasa, `core/` schemas FastAPI javob shakliga bog'lanib qoladi — transport konventi domain'ga sizadi.

### 1.5 Barrel re-export leaklari (5 ta)
`models/__init__`, `schemas/__init__`, `constants/__init__`, `core/__init__`, `db/utils/__init__` — barchasi IN'ni OUT bilan yonma-yon re-export qiladi.

**Nima sinadi (eng xatarlisi `core/__init__`):** u `security`, `cache`, `logging_config`, `rate_limiter` (aiogram-coupled), `integrations` (GA analytics), `tasks` (APScheduler + `aiogram.Bot`) ni bitta flat namespace'ga yig'adi. `from app.core import ...` bitta importi butun infra graf'ini sudraydi. Trimmed domain-only barrel yozilmasa, `core/` importi = butun legacy graf importi.

### 1.6 Domain exception leak — `core/exceptions.py`
`MediaContentNotFound`/`InvalidInput`/`TezKinoError` (IN) `PaymentError`/`MiddlewareError`/`IntegrationError`/`TaskError` (OUT) bilan bitta faylda. Toza Python, transport yo'q — leak past, lekin non-goal payment/middleware nomlari domain modulida qoladi.

### 1.7 Model relationship leaklari — `user.py`, `media.py`
- `user.py`: ozg'in identity 9 ta OUT relationship'ni — `search_history`(:49)/`audit_logs`/`preferences`/`ratings`/`subscriptions`/`transactions`/`notifications`/`user_activities`/`feedbacks` — va `get_localized_text(AsyncSession)` metodini sudraydi → OUT `system`/`media` model'lariga tranzitiv bog'lanish (`search_history` media.py'dagi `SearchHistory`'ga back_populates).
- `media.py`: `Tag` + `tags` relationship + `SearchHistory` hech qaysi JTBD-query'da ishlatilmaydi, lekin `MediaContent` bilan bir faylda; `get_media_content_by_id`'dagi `selectinload(tags)` eager-load ham OUT `associations`'ga bog'lanadi.

**Nima sinadi:** relationship'lar strip qilinmasa, IN media/user modeli `Base.metadata` orqali `subscriptions`, `transactions`, `tags`, `search_history` jadvallarini olib keladi.

---

## 2. Coupling smell'lari — decoupling ishi va effort baholash

Effort birligi: S = < 0.5 kun, M = 0.5–1.5 kun, L = 1.5–3 kun (bitta muhandis, testlar bilan). SPLIT modul soni 20; quyidagilar kritik yo'llar.

| # | Coupling smell | Fayl(lar) | Decoupling qadami | Effort | Xavf agar qilinmasa |
|---|---|---|---|---|---|
| 1 | **Audit dependency-leak** | `query_utils.py`, `media_queries.py`, `episode_queries.py`, `media_file_queries.py` | Barcha o'qish yo'llarining `except` bloklarini audit chaqiruvisiz qayta yoz (domain istisno raise qil); `get_object_or_none` audit error-path'ini olib tashla; faqat `normalize_search_query` 0-coupling bilan ko'chadi. | **L** (4 fayl × except-rewrite + regression test) | ADR-001 buzilishi + `audit_logs` metadata'ga sizadi |
| 2 | **aiogram FSM → identity CRUD** | `user_crud_queries.py`, `fsm_storage.py` | `StorageKey`/`fsm_storage` importini uz; identity add/upsert/get'ni ajrat; FSM reset'ni transport (GDPR handler) chetiga qoldir; audit-coupled `get_object_or_none` ham qayta yoziladi. | **M** | `aiogram` core'ga bevosita import |
| 3 | **god-config split** | `config/settings.py`, `config/__init__.py` | Core subset'ni (DB/pagination/i18n/tz/cache) alohida settings class'ga ajrat; transport subset API chetida qolsin; singleton barrel'ni bo'l. | **M** (env-var kontrakt sinovi bilan) | Transport env-var'lar core'ni ushlab turadi |
| 4 | **FastAPI konvertlar** | `schemas/_base.py` | ORM base + Pagination/Filter'ni ajrat; `BaseResponse`/`ErrorResponse`/`ApiErrorDetail` API layer'ga ko'chir. | **S** | Transport konvent domain'da |
| 5 | **Barrel trim (5 ta)** | `models/__init__`, `schemas/__init__`, `constants/__init__`, `core/__init__`, `db/utils/__init__` | Har biriga domain-only trimmed barrel yoz; OUT re-export'larni olib tashla. `core/__init__` eng muhim (infra graf sudraydi). | **M** (5 barrel, mexanik lekin `core/__init__` ehtiyotkorlik talab qiladi) | Bitta import = butun legacy graf |
| 6 | **User model trim** | `user.py`, `schemas/users.py` | Ozg'in identity'ni ajrat; 9 relationship strip — `search_history`/`audit_logs`/`preferences`/`ratings`/`subscriptions`/`transactions`/`notifications`/`user_activities`/`feedbacks` + `get_localized_text(AsyncSession)`; schema'dan `UserActivity`/`UserPreferences` strip. | **M** | OUT jadvallar metadata'ga; `search_history` back_populates dangling |
| 7 | **Media model trim** | `media.py`, `enums.py`, `associations.py` | `ratings`/`search_history`/`tags` relationship + `Rating`/`SearchHistory`/`Tag` klasslar strip; `selectinload(ratings)`+`selectinload(tags)` olib tashla; media enum FAQAT `MediaContentType`/`MovieFileType` IN — `ContentRating` (1–5 yulduz reyting) OUT; `associations.py` butunlay OUT. | **M** | `ratings`/`tags`/`search_history` metadata'ga; `configure_mappers()` |
| 8 | **Domain exception split** | `core/exceptions.py` | 4 domain istisnoni ajrat; Payment/Middleware/Integration/Task istisnolarini transport/infra'da qoldir. | **S** | Past — kosmetik leak |
| 9 | **Constants trim** | `constants/__init__`, `constants/general.py`, `constants/base_enums.py` | IN `base_enums`/`general`'ni ajrat; `cache_keys`/buttons/`bot_text_keys` OUT. | **S** | UI/cache konstantalari core'da |

**Jami baholash:** kritik yo'l ~ 8–12 kun (audit-rewrite [L] + FSM decouple [M] + config split [M] eng og'iri). Bu "toza lift" emas — SPLIT modullarning ko'pi kod o'zgartirishni talab qiladi, shunchaki fayl ko'chirishni emas.

---

## 3. Migration / Alembic reversibility (CONSTITUTION §4)

CONSTITUTION §4 har migratsiya reversible (`downgrade()` to'liq) bo'lishini talab qiladi. Holat:

- **Reversibility — DROP TYPE bo'shlig'i (review 1.5'da LOW → HIGH):** `f23365a5d4a8_initial_data.py` `downgrade()` `drop_table`/`drop_index` qiladi, lekin **0 ta DROP TYPE**. Media enumlar `create_type=False` bilan (`media.py:37,46,188,236`) — CREATE TYPE migratsiya zimmasida; mos DROP TYPE bo'lmasa, downgrade'dan keyin enum type'lar (`media_content_type_enum`, `movie_file_type_enum`) DB'da omon qoladi va re-upgrade **'type already exists'** bilan sinadi → **CONSTITUTION §4 buziladi**. Talab: IN-only baseline `downgrade()` yaratgan enum type'larini `.drop(bind)` qilsin; baseline DoD'ga **upgrade→downgrade→upgrade round-trip testi** qo'shilsin.

- **Metadata mexanizmi kapkoni (review 1.5'da TUZATILDI):** dastlab sabab `env.py`/barrel import-tartibi deb baholangan edi — **noto'g'ri diagnoz**. `Base` yagona `DeclarativeBase` (`base.py:10`); `Base.metadata` jadvalni **klass DEFINE bo'lganda** ro'yxatga oladi, `__all__` re-export'dan EMAS. `models/__init__.py:11` `media.py`'ni import qiladi → `Rating`/`SearchHistory`/`Tag` klass tanalari bajarilib, jadvallari `Base.metadata`'ga **barrel trim'dan qat'i nazar** tushadi. Barrel-trim kerak-lekin-**yetarsiz** (yolg'on ishonch berardi).

  **To'g'ri yechim (2 variant — ADR-002/1.7 tanlaydi):**
  - **ADR-003 qarori: (A)** core'ga alohida `DeclarativeBase`/`MetaData`. Lekin YETARLI EMAS — OUT klasslar (`Rating`/`SearchHistory`/`Tag`/`UserPreferences`) jismonan olib tashlanadi + OUT relationship string'lar strip + `assert set(Base.metadata.tables) == IN-set` (shartsiz extraction DoD).
  
  `env.py` `target_metadata` va import-tartibi — 'yechim' emas, **downstream tekshiruv** xolos. Faqat barrel'ga tayanish core baseline'ni ifloslantiradi.

- **Split-migration xavfi:** yagona `initial_data` migratsiyasi **26 jadvalni** bitta faylda yaratadi (core + non-goal aralash). Core baseline faqat IN jadvallarni yaratishi kerak. Migratsiyani bo'lish reversibility'ni saqlashi kerak — yangi baseline'ning `downgrade()` faqat o'zi yaratgan IN jadvallarni drop qilsin, OUT jadvallarga tegmasin.

---

## 4. Schema compatibility risk (platform / backend bilan)

Bu **blokerlik darajasidagi** xavf — Boundary Map "Ochiq savol 3" da qayd etilgan.

- **Schema bo'shlig'i (net-new):** legacy'da **favorites jadvali ham, resume-position jadvali ham YO'Q**. Ikkala IN JTBD (`resume`, `favorites`) mavjud jadvalni ko'chirish bilan qanoatlanmaydi — core baseline migratsiyasi bu jadvallarni **noldan yaratishi** shart. Ya'ni ajratish "mavjud schema'ni bo'lish" emas, "yangi schema qo'shish + eski schema'ni bo'lish" ishi.

- **AuditMixin FK bog'liqligi:** `base.py`'dagi `AuditMixin` `created_by`/`updated_by` ni `users.telegram_id`'ga FK qiladi. Har IN model bu mixin'ni oladi. Agar platform/backend `users` jadvalini o'z schema'sida boshqarsa, core va platform o'rtasida `users` egaligi bo'yicha nizo bo'ladi — kim `users`'ni yaratadi/migratsiya qiladi degan savol hal qilinishi kerak.

- **Enum kontrakt sirg'anishi:** `enums.py` SPLIT — media enum'lar IN, `PaymentStatus`/`NotificationType`/`PermissionLevel`/`LogType` OUT. Agar platform/backend OUT enum'larni (masalan `PaymentStatus`) o'z DB'sida saqlab, core esa `MediaContentType`'ni saqlar ekan, enum qiymatlari DB darajasida bir xil `type` sifatida coexist qilishi kerak — Postgres enum type nomlari to'qnashmasligi tekshirilsin.

- **Entitlement — ✅ ADR-003'da HAL QILINDI (risk core'dan chiqdi):** entitlement API-layer port (`API → EntitlementService → core`); core'da `CanWatch` port/seam **umuman yo'q**. Port kontrakti — API'ning ichki ishi, core-boundary riski emas. Legacy gate'lar (`payment_queries`/`channel_queries`/`SubscriptionFilter`) OUT bo'lib qoladi.

- **FTS funksional-indeks yo'qolishi (review 1.5, HIGH):** find title-search `ix_mediacontent_fts` funksional GIN indeksiga tayanadi — `to_tsvector('pg_catalog.english', title || ' ' || description)` (`migration:198`). **Autogenerate ekspression/funksional indekslarni chiqarmaydi** — IN-only baseline avtomatik generatsiya qilinsa, indeks tushib qoladi va FTS katta hajmda seq-scan'ga aylanadi. Qo'shimcha: indeks tili `english` hardcoded, querylar esa `fts_lang` (`SUPPORTED_LANGUAGES` = uz/ru ham) uzatadi — tsvector til mos kelmasligi. Talab: indeksni baseline'ga **qo'lda** yoz (`op.create_index(..., postgresql_using='gin')`) va english-vs-multilang tsvector'ni hal qil.

---

## 5. Xavf jadvali (eng yuqori xavf birinchi)

| Risk | Ehtimol | Ta'sir | Yumshatish |
|---|---|---|---|
| **Schema bo'shlig'i: favorites + resume-position jadvali legacy'da yo'q** — ikkala IN JTBD net-new schema talab qiladi | Yuqori (aniqlangan fakt) | **Bloker** — core baseline'siz resume/favorites ishlamaydi | Sprint 1 boshida yangi jadval schema'sini loyihalash; baseline migratsiyaga IN jadvallar bilan birga kirit; FK core.users(telegram_id)'ga |
| **Reversibility: enum DROP TYPE yo'q** — downgrade enum type'larni dropramaydi (`create_type=False`), re-upgrade 'type already exists' bilan sinadi | Yuqori (aniqlangan fakt) | Yuqori — CONSTITUTION §4 buziladi | Baseline `downgrade()`'ga enum-type `.drop()`; upgrade→downgrade→upgrade round-trip testi DoD'da |
| **FTS funksional GIN indeks yo'qoladi** — autogenerate `to_tsvector(...)` ekspression indeksini chiqarmaydi | Yuqori (default xatti-harakat) | Yuqori — find title-search seq-scan'ga tushadi (+ english-vs-multilang) | Indeksni baseline'ga qo'lda yoz; tsvector tilini `fts_lang` bilan moslashtir |
| **Audit dependency-leak** — find/watch o'qishlari `audit_queries`→`system.AuditLog` (OUT) ga tranzitiv bog'liq | Yuqori | Yuqori — ADR-001 buzilishi + `audit_logs` metadata'ga sizadi | Ajratishdan OLDIN 4 faylning `except` bloklarini audit'siz qayta yoz (domain istisno raise); `get_object_or_none` audit error-path'ini olib tashla; regression test |
| **Metadata: OUT jadvallar sizadi** — jadval klass DEFINE bo'lganda `Base.metadata`'ga tushadi (barrel trim yetarsiz) | Yuqori (default xatti-harakat) | Yuqori — "toza" core baseline buziladi, §4 chegarasi buziladi | **ADR-003:** (A) core `MetaData` + shartsiz OUT-klass/relationship strip + `assert Base.metadata.tables == IN-set`; `env.py target_metadata` = core Base |
| **aiogram FSM leak** `user_crud_queries.py` → `StorageKey`/`fsm_storage` | Yuqori | Yuqori — `aiogram` core'ga bevosita import (ADR-001) | Identity CRUD'ni ajrat; FSM reset'ni transport chetiga; GDPR delete FSM qadamini handler'ga ko'chir |
| **`core/__init__` flat barrel** — bitta import butun infra graf'ini (rate_limiter/tasks/integrations, aiogram-coupled) sudraydi | Yuqori | Yuqori — `core/` importi = legacy graf importi | Domain-only trimmed barrel yoz; infra re-export'larni olib tashla; boshqa 4 barrel'ni ham trim qil |
| **`users` egaligi → ADR-003'da HAL QILINDI (core-owned)** — endi platform reconciliation | Yuqori (aniqlangan) | Yuqori — platform `User`(id-PK)/`WatchProgress` dedup + FK re-point | core `users`(telegram_id-PK) yaratadi; platform lokal `User` olib tashlanadi → core.users'ga FK; `auth_version` platform auth jadvaliga; `WatchProgress` retire (§2) |
| **god-config split** — transport env-var'lar (bot token/webhook/Sentry) core'ni ushlab turadi | O'rta | O'rta — core'ni transport'siz test/qayta-ishlatib bo'lmaydi | Core settings subset'ni ajrat; env-var kontraktini sinovdan o'tkaz; transport config API chetida |
| **Entitlement port → ADR-003'da HAL QILINDI** | — | — | API-layer (`EntitlementService`); core'da port yo'q → risk core-boundary'dan chiqarildi |
| **Model relationship strip to'liq emas** (`media.py`: `ratings`/`search_history`/`tags` + `Rating`/`SearchHistory`/`Tag` klasslar; `user.py`: subscriptions/transactions/ratings/...) | Yuqori (review 1.5) | Yuqori — dangling `back_populates` → `configure_mappers()` birinchi query'da crash | To'liq relationship+klass strip; `selectinload(ratings)`+`selectinload(tags)` olib tashla; `configure_mappers()` assertion |
| **Enum type to'qnashuvi** — SPLIT `enums.py` core/platform o'rtasida Postgres enum nomi konflikti | Past | O'rta — DB darajasida enum coexistence muammosi | Media enum'larni ajrat; enum type nomlari unique ekanini tekshir; ownership'ni hujjatlashtir |
| **FastAPI konvert leak** `schemas/_base.py` | Past | Past — transport konvent domain'da | `BaseResponse`/`ErrorResponse`/`ApiErrorDetail`'ni API layer'ga ko'chir |
| **Domain exception leak** `core/exceptions.py` (Payment/Middleware nomlari) | Past | Past — kosmetik | 4 domain istisnoni ajrat; qolganini transport/infra'da qoldir |

---

## Xulosa

Extraction "toza lift" emas. Kod-o'zgartirish ishlari: audit dependency-leak import-cut (**M**, bare re-raise — yangi exception taksonomiyasi shart emas), aiogram FSM decouple (**M**), god-config split (**M**), **to'liq model relationship+klass strip** (`ratings`/`Rating`/`SearchHistory`/`Tag`; aks holda `configure_mappers()` crash). Loyihalash blokeri: favorites/resume-position schema **net-new**. **Migration (review 1.5'da qayta baholandi):** reversibility LOW emas — enum **DROP TYPE yo'q** (§4 buziladi) va **FTS funksional GIN indeks** autogenerate'da yo'qoladi; ikkalasi baseline'ga qo'lda kiritiladi + round-trip test. Metadata sizishi barrel emas, **klass-define** darajasida — core'ga alohida `MetaData` yoki IN-only klass fayllari kerak. Platform bilan nozik nuqtalar **ADR-003'da hal qilindi**: `users` **core-owned** (platform reconciliation kerak — `User`/`WatchProgress` dedup, `auth_version` ko'chirish, FK re-point core.users.telegram_id'ga); entitlement **API-layer** (core'da CanWatch yo'q).
