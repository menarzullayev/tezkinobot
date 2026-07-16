# Boundary Map — core/ ajratish chegarasi

Langar (Sprint 1, product-owner 2026-07-16): `core/` faqat 3 JTBD'ga xizmat qiladi — **find** (qidiruv/janr/yil/raqamli-kod), **watch** (o'zbek dublyaj oqimi, ad-free), **resume** (davom ettirish) va **favorites**. To'lov haqida core HECH NARSA bilmaydi — entitlement API-layer'da (ADR-003, `EntitlementService`); core'da seam yo'q. ADR-001: `core/` `aiogram`/`fastapi` import qilmaydi. Har bir verdikt endi tasdiqlangan legacy `file:line` dalili bilan ta'minlangan (o'ng ustun). Ushbu xarita 9 adversarial e'tirozdan keyin yakuniy: **5 verdikt o'zgardi** (audit dependency-leak va JTBD-honesty linzalari bo'yicha).

> **ADR-003 (2026-07-16) — quyidagi ba'zi 'A/B' va 'CanWatch seam' bandlarini supersede qiladi:** (1) Metadata = **A** (core o'z `MetaData`'si) + shartsiz klass/relationship strip + `assert Base.metadata.tables == IN-set`. (2) Entitlement = **API-layer** (`EntitlementService`) — core'da `CanWatch`/entitlement yuzasi YO'Q. (3) `users` **core-owned**, Preferences OUT. Batafsil: `docs/adr/ADR-003-core-design-decisions.md`.

## Models (`app/db/models/`)

| Fayl/Modul | Verdikt | JTBD | Sabab | Ishonch | Dalil (file:line) |
|---|---|---|---|---|---|
| `base.py` | IN | infra | `DeclarativeBase` + `AuditMixin` — har bir IN model'ning ORM poydevori, transport'siz, 0 dep. | high | `base.py:10`<br>`base.py:19`<br>`base.py:7` |
| `enums.py` | SPLIT | find, watch | Faqat `MediaContentType`/`MovieFileType` IN. **Tuzatildi (review 1.5):** `ContentRating` — 1–5 yulduzli reyting enum (`ONE_STAR..FIVE_STARS`, o'lik kod, 0 iste'molchi) → rating non-goal bilan **OUT**; `PaymentStatus`/`NotificationType`/`FeedbackStatus`/`PermissionLevel`/`LogType` ham non-goal. | high | `enums.py:115` IN<br>`enums.py:127` IN<br>`enums.py:137` ContentRating→OUT |
| `media.py` | SPLIT | find, watch | `MediaContent`/`Movie`/`Series`/`Cartoon`/`MediaFile`/`Episode` IN. **Tuzatildi (review 1.5):** OUT relationship'lar TO'LIQ — `ratings`(:58)→`Rating`, `search_history`(:60), `tags`(:63); `Rating`(:200)/`SearchHistory`(:153)/`Tag`(:245) klasslari SHU faylda DEFINE qilingan → jismonan olib tashla, aks holda dangling `back_populates` → `configure_mappers()` xatosi. | high | `media.py:21`<br>`media.py:58` ratings→OUT<br>`media.py:200` Rating cls<br>`media.py:63` tags |
| `user.py` | SPLIT | resume, favorites | `telegram_id` identity resume/favorites uchun kerak, lekin model `subscriptions`/`transactions`/`notifications`/`feedbacks` relationship'lari va `get_localized_text(AsyncSession)`'ni sudraydi — ozg'in identity'ni ajrat, qolganini tashla. | high | `user.py:32`<br>`user.py:53`<br>`user.py:60` |
| `system.py` | OUT | non-goal | Hammasi non-goal: payment, subscription, notification, audit, analytics, admin, FSM, feedback, health. | high | `models/system.py:100` |
| `associations.py` | **OUT** ⟵ IN | non-goal | **E'tiroz qabul qilindi:** `media_content_tags` M2M'ni birorta find/watch/resume/favorites query join qilmaydi (janr `MediaContent.genre` string'dan; yagona iste'molchi `get_media_content_by_id`'dagi ixtiyoriy `selectinload(tags)` ko'rsatish eager-load). `tag_queries=OUT` bilan izchil — o'lik taksonomiya jadvalini core'ga sudramaslik. | high | `associations.py:10` |
| `__init__.py` | SPLIT | infra | Aggregator IN media/user'ni OUT system model'lar bilan re-export qiladi — faqat ajratilgan model'lar uchun qisqartirilgan barrel kerak. | medium | `models/__init__.py:11`<br>`models/__init__.py:25`<br>`models/__init__.py:44` |

## Content queries (`app/db/queries/`)

| Fayl/Modul | Verdikt | JTBD | Sabab | Ishonch | Dalil (file:line) |
|---|---|---|---|---|---|
| `media_queries.py` | **SPLIT** ⟵ IN | find, watch | Asosiy find engine (FTS+ILIKE, janr/yil/type, `get_by_numeric_id`/`custom_code`). **E'tiroz qabul qilindi:** har bir o'qish yo'lining `except` bloki `query_utils.handle_query_exception` → `audit_queries.add_audit_log_independent` → `models.system.AuditLog` (OUT) chaqiradi. Toza IN lift emas — `except` bloklarini qayta yozish + admin CRUD'ni kesish kerak. | high | `media_queries.py:225`<br>`media_queries.py:115`<br>`media_queries.py:236`<br>`query_utils.py:38` |
| `episode_queries.py` | **SPLIT** ⟵ IN | watch, find | Epizod lookup + tartiblangan ro'yxat playable `telegram_file_id`'ni beradi. **E'tiroz qabul qilindi:** `get_episode`/`get_all_episodes_for_series` audit-coupled (`handle_query_exception` + `get_object_or_none`) — audit yo'lini uzmasdan lift bo'lmaydi. | high | `episode_queries.py:90`<br>`episode_queries.py:74`<br>`episode_queries.py:96` |
| `media_file_queries.py` | **SPLIT** ⟵ IN | watch | `get_media_files_for_content` — instant-watch oqim manbasini (file_id/type/size) beradi. **E'tiroz qabul qilindi:** aynan shu o'qish `handle_query_exception` → audit (OUT) ga bog'langan. | medium | `media_file_queries.py:76`<br>`media_file_queries.py:82` |
| `tag_queries.py` | OUT | non-goal | Janr find `MediaContent.genre` string'dan, `Tag` entity'dan emas; tag-browse CRUD Sprint 1 find yo'lida emas. | medium | `tag_queries.py:14` |
| `search_history_queries.py` | OUT | non-goal | Qidiruv hodisalari log'i — resume/favorites store emas; find'ga query kerak, uning tarixi emas. | high | `search_history_queries.py:23` |
| `channel_queries.py` | OUT | non-goal | Majburiy-obuna/join-to-watch gate — payment-agnostic invariant chetlatgan entitlement. | high | `channel_queries.py:12` |
| `optional_link_queries.py` | OUT | non-goal | Klik-hisobli promo linklar — marketing + analytics. | high | `optional_link_queries.py:37` |
| `bot_text_queries.py` | OUT | non-goal | Lokalizatsiya UI matn store — presentation/transport. | high | `bot_text_queries.py:11` |
| `predefined_reply_queries.py` | OUT | non-goal | Tayyor bot javoblari — transport UX config. | high | `predefined_reply_queries.py:8` |

## User & operatsion queries (`app/db/queries/`)

| Fayl/Modul | Verdikt | JTBD | Sabab | Ishonch | Dalil (file:line) |
|---|---|---|---|---|---|
| `user_crud_queries.py` | SPLIT | resume, favorites | Identity add/upsert/get resume/favorites uchun kerak, lekin modul aiogram `StorageKey` import qiladi va FSM reset uchun `fsm_storage`/session'ga bog'lanadi — identity CRUD'ni ajrat, aiogram FSM plumbing'ni uz. (Qo'shimcha: audit-coupled `get_object_or_none` ham qayta yoziladi.) | high | `user_crud_queries.py:18`<br>`user_crud_queries.py:259`<br>`user_crud_queries.py:261`<br>`user_crud_queries.py:159` |
| `user_preferences_queries.py` | OUT | non-goal | Preferences/timezone/notifications/A-B welcome — sozlama, resume/favorites state emas. | high | `user_preferences_queries.py:14`<br>`user_preferences_queries.py:41` |
| `user_management_queries.py` | OUT | non-goal | Admin user list/search/count. | high | `user_management_queries.py:23` |
| `user_activity_log_queries.py` | OUT | non-goal | `UserActivity` audit/analytics izi. | high | `user_activity_log_queries.py:11` |
| `user_analytics_queries.py` | OUT | non-goal | DAU/MAU/cohort retention. | high | `user_analytics_queries.py:26` |
| `user_export_queries.py` | OUT | non-goal | Admin CSV/JSON eksport. | high | `user_export_queries.py:26` |
| `notification_queries.py` | OUT | non-goal | Rejalashtirilgan push/broadcast. | high | `notification_queries.py:23` |
| `feedback_queries.py` | OUT | non-goal | Feedback workflow. | high | `feedback_queries.py:13` |
| `rating_queries.py` | OUT | non-goal | Rating/sharh — aniq non-goal. | high | `rating_queries.py:24` |
| `payment_queries.py` | OUT | non-goal | Subscriptions + transactions; `EntitlementService` (API-layer) o'rab oladigan legacy adapter. | high | `payment_queries.py:13` |
| `audit_queries.py` | OUT | non-goal | Audit-log yozuv primitivlari — cross-cutting. Bu **media/episode/media_file/user_crud/query_utils SPLIT'larining ildizi** (transitiv leak manbai). | high | `audit_queries.py:65` |
| `admin_settings_queries.py` | OUT | non-goal | `GlobalSetting` CRUD + admin-id ro'yxati. | high | `admin_settings_queries.py:12` |
| `health_check_queries.py` | OUT | non-goal | `HealthCheckResult` — ops/monitoring. | high | `health_check_queries.py:23` |
| `_daily_stats.py` | OUT | non-goal | `DailyStats` — analytics. | high | `_daily_stats.py:11` |

## Schemas (`app/core/schemas/`)

| Fayl/Modul | Verdikt | JTBD | Sabab | Ishonch | Dalil (file:line) |
|---|---|---|---|---|---|
| `_base.py` | SPLIT | find | `CustomBaseModel` (ORM mode) + Pagination/Filter core find plumbing; FastAPI-shaklidagi `BaseResponse`/`ErrorResponse`/`ApiErrorDetail` transport javob konvertlari — base+pagination'ni ajrat, konvertlarni API layer'ga qoldir. | medium | `_base.py:20`<br>`_base.py:73`<br>`_base.py:51` |
| `content.py` | SPLIT | find, watch | `MediaContent`/`Episode`/`MediaFile` DTO'lari IN; `Rating`/`RequiredChannel`/`OptionalLink` non-goal — media DTO'larini ajrat. | high | `content.py:18`<br>`content.py:127`<br>`content.py:188` |
| `system.py` | OUT | non-goal | `BotText`/`AuditLog`/`DailyStats`/`Notification`/`GlobalSetting`/`Subscription`/`Transaction`/`HealthCheck` — hammasi non-goal. | high | `schemas/system.py:18`<br>`schemas/system.py:49` |
| `users.py` | SPLIT | resume, favorites | Identity schema kerak; `UserActivity` (analytics) + `UserPreferences` (sozlama) non-goal — faqat identity'ni ajrat. | high | `users.py:17`<br>`users.py:64`<br>`users.py:103` |
| `__init__.py` | SPLIT | infra | Aggregator IN content/user'ni OUT system bilan yassilaydi — qisqartirilgan barrel kerak. | medium | `schemas/__init__.py:9`<br>`schemas/__init__.py:37` |

## Constants & config (`app/core/constants/`, `app/config/`)

| Fayl/Modul | Verdikt | JTBD | Sabab | Ishonch | Dalil (file:line) |
|---|---|---|---|---|---|
| `constants/base_enums.py` | IN | infra | Toza `DisplayEnumMixin`/`IntEnum`/`StrEnum` — transport'siz, ajratilgan domain enum'lariga kerak. | high | `base_enums.py:7`<br>`base_enums.py:57`<br>`base_enums.py:67` |
| `constants/general.py` | IN | find | Pagination/trim/random-fetch numerik konstantalar find query'ga bevosita xizmat qiladi. | high | `general.py:27`<br>`general.py:30`<br>`general.py:38` |
| `constants/cache_keys.py` | OUT | non-goal | `required_channels`/`bot_texts`/`global_settings` cache kalitlari — infra/non-goal. | high | `cache_keys.py:13` |
| `constants/permissions.py` | OUT | non-goal | Amalga oshirilmagan bo'sh header-stub; permission logikasi non-goal. | high | `permissions.py:1` |
| `constants/inline_buttons.py` | OUT | non-goal | Telegram inline-keyboard + `callback_data` — transport/UI. | high | `inline_buttons.py:17` |
| `constants/reply_buttons.py` | OUT | non-goal | Telegram reply-keyboard — transport/UI. | high | `reply_buttons.py:17` |
| `constants/__init__.py` | SPLIT | infra | IN `base_enums`/`general`'ni OUT `cache_keys`/buttons/`bot_text_keys` bilan aralashtiradi — barrel'ni qisqart. | medium | `constants/__init__.py:9`<br>`constants/__init__.py:26`<br>`constants/__init__.py:34` |
| `constants/bot_text_keys/` | OUT | non-goal | Barcha modullar (general, user_features + 5 admin guruh + aggregator) — o'zbek UI matn katalogi, transport/presentation. | high | `general.py:1` |
| `config/settings.py` | SPLIT | find, resume | God-object: core config (DB pool/URL, pagination, i18n, timezone, cache) + transport (bot token, webhook, admin ID, broadcast, Sentry) — core subset'ini ajrat. | high | `settings.py:47`<br>`settings.py:26`<br>`settings.py:31` |
| `config/__init__.py` | SPLIT | infra | God-settings singleton barrel'i — settings split'ga ergashadi. | medium | `config/__init__.py:8` |

## Infra & persistence (`app/core/`, `app/db/`, `alembic/`)

| Fayl/Modul | Verdikt | JTBD | Sabab | Ishonch | Dalil (file:line) |
|---|---|---|---|---|---|
| `core/exceptions.py` | SPLIT | find, watch | `MediaContentNotFound`/`InvalidInput`/`TezKinoError` core; `PaymentError`/`MiddlewareError`/`IntegrationError`/`TaskError` non-goal — domain istisnolarini ajrat. | high | `exceptions.py:8`<br>`exceptions.py:58`<br>`exceptions.py:419` |
| `core/security.py` | OUT | non-goal | Fernet/bcrypt faqat admin parol auth + FSM shifrlashga xizmat qiladi; hech qaysi IN JTBD iste'mol qilmaydi. (Ochiq savolga qarang.) | medium | `security.py:143`<br>`security.py:10` |
| `core/filters.py` | OUT | non-goal | aiogram `Filter` (IsAdmin, `SubscriptionFilter`, rate-limit) — transport guard; `SubscriptionFilter` = `EntitlementService` almashtiradigan legacy gate. | high | `filters.py:6`<br>`filters.py:95` |
| `core/rate_limiter.py` | OUT | non-goal | aiogram `Message`/`CallbackQuery` import qiladi, audit yozadi — transport-coupled. | high | `rate_limiter.py:11`<br>`rate_limiter.py:146` |
| `core/integrations.py` | OUT | non-goal | Google Analytics event — analytics. | high | `integrations.py:88`<br>`integrations.py:132` |
| `core/middleware_config.py` | OUT | non-goal | aiogram `Dispatcher` middleware wiring — toza transport. | high | `middleware_config.py:4`<br>`middleware_config.py:62` |
| `core/logging_config.py` | OUT | non-goal | loguru + Telegram critical-log shipping — observability. | high | `logging_config.py:11`<br>`logging_config.py:109` |
| `core/db_whitelists.py` | OUT | non-goal | Jadval/ustun access-control guard — persistence-security, IN JTBD talab qilmaydi. | medium | `db_whitelists.py:38` |
| `core/__init__.py` | SPLIT | infra | Domain (schemas/exceptions/constants) + infra (cache/logging/rate_limiter/integrations/tasks) barrel'i — domain-only aggregator kerak. | medium | `core/__init__.py:12`<br>`core/__init__.py:74`<br>`core/__init__.py:191` |
| `core/tasks/` | OUT | non-goal | Barcha modullar (`_base`/`dynamic`/`queued`/`scheduled`/`__init__`) APScheduler/queue infra; `queued.py` aiogram `Bot` import qiladi. | high | `tasks/__init__.py:8` |
| `db/session.py` | IN | infra | Async engine/sessionmaker + `get_async_session` — har IN query kerak bo'lgan transport-agnostik wiring. | high | `session.py:74`<br>`session.py:95`<br>`session.py:98` |
| `db/__init__.py` | IN | infra | `Base`/engine/session barrel'i — core persistence kirish nuqtasi. | medium | `db/__init__.py:9`<br>`db/__init__.py:12` |
| `db/utils/query_utils.py` | SPLIT | find | **E'tiroz tozalandi:** `normalize_search_query` yagona toza lift; `get_object_or_none` o'zi `handle_query_exception` → `audit_queries` (OUT) chaqiradi — u ham audit yo'lini olib tashlash uchun qayta yoziladi; `handle_query_exception`/`add_audit_log_transactional` tashlanadi. | high | `query_utils.py:120`<br>`query_utils.py:101`<br>`query_utils.py:11` |
| `db/utils/__init__.py` | SPLIT | find | Barrel find-foydali + audit helper'larini re-export qiladi — ajratilganlariga qisqart. | medium | `utils/__init__.py:12`<br>`utils/__init__.py:10` |
| `db/fsm_storage.py` | OUT | non-goal | aiogram `BaseStorage` — aiogram-specific FSM plumbing. | high | `fsm_storage.py:14`<br>`fsm_storage.py:23` |
| `alembic/env.py` | IN | infra | **E'tiroz qisman:** SPLIT flip rad — fayl o'zi generik async migration runner, ichida ajratiladigan aralashma yo'q. Biroq `target_metadata` uchun **trimmed core barrel'ni import qilishi shart** (legacy `models/__init__`'ni emas), aks holda OUT jadvallar `Base.metadata`'ga kiradi (Decoupling bo'limiga qarang). | medium | `env.py:60`<br>`env.py:28`<br>`env.py:19` |
| `alembic/versions/f23365a5d4a8_initial_data.py` | SPLIT | find, watch | Bitta migratsiya 24 jadvalni yaratadi (core + non-goal aralash); core baseline faqat IN jadvallarni yaratsin. **Favorites/resume-position jadvali legacy'da YO'Q — ikkalasi ham yangi schema talab qiladi.** | high | `f23365a5d4a8_initial_data.py:168`<br>`f23365a5d4a8_initial_data.py:269`<br>`f23365a5d4a8_initial_data.py:21` |
| `alembic/script.py.mako` | IN | infra | Reversible-migration revision shabloni — generik infra. | high | `script.py.mako:21`<br>`script.py.mako:26` |

## Handlers (`app/handlers/`) — barchasi transport chetida

| Fayl/Modul | Verdikt | JTBD | Sabab | Ishonch | Dalil (file:line) |
|---|---|---|---|---|---|
| `users/deep_linking.py` | **OUT** ⟵ SPLIT | non-goal | **E'tiroz qabul qilindi:** raqamli-kod find logikasi allaqachon `get_media_content_by_numeric_id`'da (SPLIT engine). Handler'da yagona non-transport qadam `int(value)` — haqiqiy domain kernel emas; qolgani Router/Bot/`edit_or_send_message` + referral shoxi (non-goal). Ajratiladigan narsa yo'q. | high | `deep_linking.py:13`<br>`deep_linking.py:86`<br>`deep_linking.py:4` |
| `users/tmp/search_content_by_name.py` | OUT | non-goal | 0-baytli bo'sh transport stub (title-find). | high | `search_content_by_name.py` (0-bayt) |
| `users/tmp/search_content_by_code.py` | OUT | non-goal | 0-baytli stub (raqamli-kod find). | high | `search_content_by_code.py` (0-bayt) |
| `users/tmp/inline_mode_handler.py` | OUT | non-goal | 0-baytli stub (inline-query). | high | `inline_mode_handler.py` (0-bayt) |
| `users/tmp/random_content.py` | OUT | non-goal | 0-baytli stub (random/discover). | high | `random_content.py` (0-bayt) |
| `users/tmp/media_interaction.py` | OUT | non-goal | 0-baytli stub (watch/play). | high | `media_interaction.py` (0-bayt) |
| `users/tmp/episode_selection.py` | OUT | non-goal | 0-baytli stub (episode picker). | high | `episode_selection.py` (0-bayt) |
| `users/tmp/history_command.py` | OUT | non-goal | 0-baytli stub (resume); kerakli resume query surface legacy'da hali yo'q. | high | `history_command.py` (0-bayt) |
| `users/profile_settings.py` | OUT | non-goal | Til/profil sozlamasi — transport + settings. | high | `profile_settings.py:18`<br>`profile_settings.py:11` |
| `users/start_command.py` | OUT | non-goal | `/start`, faqat `User` annotatsiya — toza transport. | high | `start_command.py:20`<br>`start_command.py:27` |
| `users/subscription_verification.py` | OUT | non-goal | Majburiy kanal-obuna gate — transport + gating. | high | `subscription_verification.py:22`<br>`subscription_verification.py:33` |
| `users/referral.py` | OUT | non-goal | Referral crediting — non-goal. | high | `referral.py:17`<br>`referral.py:48` |
| `users/onboarding_handlers.py` | OUT | non-goal | `increment_daily_stat` + preferences — ikkalasi non-goal. | high | `onboarding_handlers.py:18`<br>`onboarding_handlers.py:19` |
| `general/errors.py` | OUT | non-goal | Global error handler + audit + preferences. | high | `errors.py:79`<br>`errors.py:23`<br>`errors.py:28` |
| `users/feedback_start_handlers.py` | OUT | non-goal | Feedback flow — non-goal. | high | `feedback_start_handlers.py:15`<br>`feedback_start_handlers.py:25` |
| `users/feedback_submission_handlers.py` | OUT | non-goal | Feedback submission — non-goal. | high | `feedback_submission_handlers.py:20`<br>`feedback_submission_handlers.py:25` |
| `admin/feedback_admin_handlers/base_actions.py` | OUT | non-goal | Admin feedback triage. | high | `base_actions.py:12`<br>`base_actions.py:27` |
| `admin/feedback_admin_handlers/custom_reply.py` | OUT | non-goal | Admin custom feedback javob. | high | `custom_reply.py:35`<br>`custom_reply.py:13` |
| `admin/feedback_admin_handlers/status_replies.py` | OUT | non-goal | Admin status feedback javob. | high | `status_replies.py:34`<br>`status_replies.py:17` |

---

## SPLIT (decoupling kerak) — coupling smell'lari

- **Audit dependency-leak (yangi, eng muhim kesib o'tuvchi ish):** `query_utils.handle_query_exception` → `audit_queries.add_audit_log_independent` → `models.system.AuditLog` (OUT). Bu bitta zanjir `media_queries` / `episode_queries` / `media_file_queries`'ni IN'dan **SPLIT**ga tushirdi va `get_object_or_none`'ni "toza lift" bo'lmagan holga keltirdi. **Decoupling qadami:** ajratishdan oldin `except` bloklardan audit chaqiruvini uz. **Tuzatildi (review 1.5):** kesik aslida **import-graph darajasida** — `query_utils.py:11` top-level import + 3 query faylning import qatorlari; bare `raise` (re-raise) yetarli, yangi domain-exception taksonomiyasi SHART EMAS. Faqat `normalize_search_query` 0-coupling bilan ko'chiriladi.
- **aiogram FSM → `user_crud_queries.py`:** `StorageKey` import + `fsm_storage`/session'ga bog'liqlik. Identity CRUD'ni ajrat, FSM reset plumbing'ni transport'ga qoldir.
- **god-config → `config/settings.py` (+`__init__`):** DB/pagination/i18n/timezone/cache subset'ini ajrat; bot token/webhook/admin/Sentry transport'da qoladi.
- **FastAPI konvertlari → `schemas/_base.py`:** ORM base + pagination IN; `BaseResponse`/`ErrorResponse` API layer'ga.
- **Barrel'lar → `models/__init__`, `schemas/__init__`, `constants/__init__`, `core/__init__`, `db/utils/__init__`:** hammasi IN'ni OUT bilan re-export qiladi — domain-only trimmed barrel yoz.
- **Metadata mexanizmi → core `MetaData` (review 1.5'da TUZATILDI):** `Base.metadata` jadvalni **klass DEFINE bo'lganda** ro'yxatga oladi, barrel `__all__` re-export'dan EMAS. `models/__init__` trim qilish YETARLI EMAS — `media.py` import bo'lishi bilanoq `Rating`/`SearchHistory`/`Tag` klass tanalari bajarilib, jadvallari `Base.metadata`'ga tushadi. **ADR-003 qarori: (A)** core'ga alohida `DeclarativeBase`/`MetaData`. Lekin bu YETARLI EMAS — OUT klasslar (`Rating`/`SearchHistory`/`Tag`/`UserPreferences`) jismonan olib tashlanadi + OUT relationship string'lar strip qilinadi + `assert set(Base.metadata.tables) == IN-set` (shartsiz DoD). `env.py target_metadata` = **core** Base (legacy `app.db.models.Base` emas); import-tartibi — 'yechim' emas, downstream tekshiruv.
- **Media model tozalash → `models/media.py` (review 1.5'da kengaytirildi):** `MediaContent`'dan TO'LIQ strip — `ratings`(:58)/`search_history`(:60)/`tags`(:63) relationship'lari; `Rating`(:200)/`SearchHistory`(:153)/`Tag`(:245) klass ta'riflari shu faylda, jismonan olib tashla. `media_queries.py:207-208`'dagi `selectinload(ratings)`+`selectinload(tags)` ham. Extraction DoD: `configure_mappers()` import-purity assertion.
- **User model tozalash → `models/user.py`:** `telegram_id` identity qoladi; strip (9 relationship) — `search_history`(:49)/`audit_logs`/`preferences`/`ratings`/`subscriptions`/`transactions`/`notifications`/`user_activities`/`feedbacks` va `get_localized_text(AsyncSession)`. **`search_history`(:49) muhim** — u `media.py`'dan olib tashlanadigan `SearchHistory`'ga `back_populates` qiladi; qoldirilsa `configure_mappers()` uziladi. Aks holda IN User metadata OUT jadvallarni sudraydi.
- **Domain istisnolar → `core/exceptions.py`:** domain 4tasi ajratiladi; `Payment`/`Middleware`/`Integration`/`Task` istisnolari transport/infra'da qoladi.

## Ochiq savollar

1. **Entitlement joyi — ✅ ADR-003'da HAL QILINDI:** entitlement API-layer port (`API → EntitlementService → core`); core'da `CanWatch`/entitlement yuzasi **umuman yo'q** (port ham, allow-all stub ham emas). `payment_queries` + `channel_queries` + `core/filters.SubscriptionFilter` legacy gate'lari OUT bo'lib qoladi; `EntitlementService` (platform/backend) core'ni chaqirishdan oldin qaror qiladi. Core ularning hech birini import qilmaydi.
2. **`security.py` (HMAC/crypto) joyi:** hozir OUT (faqat admin auth + FSM shifrlash). Ochiq: agar **watch** oqimi uchun stream-token imzolash / secret-at-rest kelajakda kerak bo'lsa (stream-proxy uchun ehtimoliy), o'shanda `hmac`/`sign` kernel'ini tor doirada ajratib olamiz — hozir spekulyativ ravishda IN qilmaymiz.
3. **Schema bo'shlig'i (blokerlik):** legacy'da **favorites ham, resume-position ham jadval YO'Q**. Ikkala IN JTBD net-yangi schema talab qiladi — core baseline migratsiyasi bu jadvallarni yaratishi kerak, faqat mavjud IN jadvallarni ko'chirish bilan cheklanmaydi.
4. **Tag taksonomiyasi kelajagi:** `associations.py` + `tag_queries` OUT deb belgilandi, chunki Sprint 1 find janr string'idan foydalanadi. Ochiq: agar keyingi sprintda strukturaviy janr/tag-browse tasdiqlansa, `Tag` model + M2M + query'lar RFC orqali qayta kiritiladi (spec FROZEN → `docs/rfc/`).
5. **Entitlement chaqiruvchisi — ✅ ADR-003'da HAL QILINDI:** API-layer port tanlandi — core yupqa use-case qatlami **OLMAYDI**; enforcement API'da, core content query'sini chaqirishdan OLDIN. Core Sprint 1'da hech qanday entitlement kod tashimaydi.
6. **ContentRating tuzatildi (review 1.5):** dastlab IN media enum deb xato belgilangan; aslida 1–5 yulduzli reyting enum + o'lik kod → OUT (rating klasteri).

## Yakuniy hisob

**IN = 7 · SPLIT = 20 · OUT = 53** (line-tally 80; jadval-qatorlar 82 — `bot_text_keys/` va `tasks/` har biri bitta yozuv sifatida foldingi). ContentRating tuzatishi enums SPLIT qatori ichida — modul-hisob o'zgarmaydi.

> **Review 1.5 tuzatishlari (CHANGES REQUESTED → tuzatildi):** ContentRating IN→OUT · model-strip ro'yxati to'liq (`ratings`+klass-drop+`configure_mappers()`) · metadata mexanizmi (klass-define, barrel emas) · audit kesigi import-level. Reversibility (enum DROP TYPE) + FTS funksional-indeks risklari `risk-analysis.md`'da. To'liq yozuv: `review-1.5.md`.

Adversarial reconciliation o'zgarishlari (5 flip, hammasi qabul qilindi 1 qisman rad bilan):
- `media_queries.py`, `episode_queries.py`, `media_file_queries.py`: **IN → SPLIT** (audit dependency-leak).
- `associations.py`: **IN → OUT** (JTBD-honesty — o'lik taksonomiya jadvali).
- `deep_linking.py`: **SPLIT → OUT** (ajratiladigan domain kernel yo'q).
- `alembic/env.py`: SPLIT flip **rad** (fayl toza infra), lekin metadata-ordering cheklovi qabul qilindi.
- `query_utils.py` va `media.py`: verdikt o'zgarmadi (SPLIT), lekin ajratish ro'yxati tuzatildi (`get_object_or_none` audit-rewrite; `Tag`+`SearchHistory` strip).
