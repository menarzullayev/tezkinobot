# Dependency Graph — core-candidate domenlar orasidagi bog'liqlik

Bu hujjat inventardagi `depends_on` ma'lumotlari va yakuniy Boundary Map asosida **IN** va **SPLIT** modullar orasidagi domen bog'liqlik grafini chizadi. Maqsad: `core/` ajratishdan oldin qaysi core moduli qaysi core moduliga tayanishini ko'rish, va qaysi qirralar (**IN/SPLIT → OUT**) kesilishi kerakligini aniqlash.

O'qish qoidasi: `A --> B` degani "A moduli B modulini import qiladi / unga tayanadi". Faqat core-candidate (IN/SPLIT) tugunlar grafda; OUT bog'liqliklar grafdan chiqarilib, pastdagi cross-boundary jadvalga ("cut" ro'yxati) ko'chirildi.

## Verdikt bo'yicha tugunlar

- **IN (7):** `models/base.py`, `constants/base_enums.py`, `constants/general.py`, `db/session.py`, `db/__init__.py`, `alembic/env.py`, `alembic/script.py.mako`.
- **SPLIT (20):** `models/enums.py`, `models/media.py`, `models/user.py`, `models/__init__.py`, `media_queries.py`, `episode_queries.py`, `media_file_queries.py`, `user_crud_queries.py`, `schemas/_base.py`, `schemas/content.py`, `schemas/users.py`, `schemas/__init__.py`, `constants/__init__.py`, `config/settings.py`, `config/__init__.py`, `core/exceptions.py`, `core/__init__.py`, `db/utils/query_utils.py`, `db/utils/__init__.py`, `alembic/versions/f23365a5d4a8_initial_data.py`.

## Core-candidate dependency graph

```mermaid
graph TD
    %% --- Foundation (IN) ---
    base["models/base.py · IN"]
    enums["models/enums.py · SPLIT"]
    base_enums["constants/base_enums.py · IN"]
    general["constants/general.py · IN"]
    settings["config/settings.py · SPLIT"]
    exceptions["core/exceptions.py · SPLIT"]
    schemas_base["schemas/_base.py · SPLIT"]

    %% --- Models (SPLIT) ---
    media["models/media.py · SPLIT"]
    user["models/user.py · SPLIT"]
    models_init["models/__init__.py · SPLIT"]

    %% --- Query utils (SPLIT) ---
    query_utils["db/utils/query_utils.py · SPLIT"]
    dbutils_init["db/utils/__init__.py · SPLIT"]

    %% --- Content queries (SPLIT) ---
    media_q["media_queries.py · SPLIT"]
    episode_q["episode_queries.py · SPLIT"]
    mediafile_q["media_file_queries.py · SPLIT"]
    usercrud_q["user_crud_queries.py · SPLIT"]

    %% --- Schemas (SPLIT) ---
    schemas_content["schemas/content.py · SPLIT"]
    schemas_users["schemas/users.py · SPLIT"]
    schemas_init["schemas/__init__.py · SPLIT"]

    %% --- Constants / config / core barrels ---
    const_init["constants/__init__.py · SPLIT"]
    config_init["config/__init__.py · SPLIT"]
    core_init["core/__init__.py · SPLIT"]

    %% --- Persistence wiring (IN) ---
    session["db/session.py · IN"]
    db_init["db/__init__.py · IN"]

    %% --- Migrations ---
    alembic_env["alembic/env.py · IN"]
    alembic_ver["alembic/…initial_data.py · SPLIT"]
    alembic_mako["alembic/script.py.mako · IN"]

    %% --- Models domain edges ---
    media --> base
    media --> enums
    media --> user
    user --> base
    user --> enums
    user --> settings
    user --> media
    models_init --> base
    models_init --> enums
    models_init --> user
    models_init --> media

    %% --- Query utils edges ---
    query_utils --> enums
    query_utils --> exceptions
    dbutils_init --> query_utils

    %% --- Content query edges ---
    media_q --> media
    media_q --> enums
    media_q --> query_utils
    media_q --> schemas_content
    episode_q --> media
    episode_q --> enums
    episode_q --> query_utils
    mediafile_q --> media
    mediafile_q --> enums
    mediafile_q --> query_utils
    usercrud_q --> user
    usercrud_q --> enums
    usercrud_q --> query_utils
    usercrud_q --> config_init
    usercrud_q --> settings
    usercrud_q --> session

    %% --- Schema edges ---
    schemas_content --> enums
    schemas_content --> schemas_base
    schemas_users --> enums
    schemas_users --> schemas_base
    schemas_init --> schemas_base
    schemas_init --> schemas_users
    schemas_init --> schemas_content

    %% --- Barrel edges ---
    const_init --> base_enums
    const_init --> general
    config_init --> settings
    core_init --> config_init
    core_init --> exceptions
    core_init --> const_init
    core_init --> schemas_init

    %% --- Persistence + migration edges ---
    session --> settings
    session --> base
    db_init --> base
    db_init --> session
    alembic_env --> settings
    alembic_env --> models_init
```

Kuzatishlar (graf strukturasi):

- **`models/enums.py` va `models/base.py` — eng chuqur ildiz.** Deyarli har bir model va query ularga tayanadi; shu bois enums SPLIT sifatida media-enum subseti ajratilishi butun grafning gigienasini belgilaydi.
- **`db/utils/query_utils.py` — uch content query'ning umumiy nuqtasi.** `media_q`/`episode_q`/`mediafile_q` uchalasi ham unga tayanadi. Query_utils'ning o'zi core ichida toza (`enums` + `exceptions`), lekin OUT tomonga **audit leak** bor (jadvalga qarang) — shuning uchun bu uch query IN emas, SPLIT.
- **`models/media.py` ↔ `models/user.py` — ikki tomonlama bog'liqlik (sikl).** `media --> user` va `user --> media`. Ajratishda bu tsiklni ehtiyotkorlik bilan kesish kerak (relationship'larni `TYPE_CHECKING`/string-ref bilan yumshatish).
- **Barrel'lar (`models/__init__`, `schemas/__init__`, `constants/__init__`, `config/__init__`, `core/__init__`) — konvergentsiya tugunlari.** Grafda ular ko'p IN tugunni to'playdi, lekin real xavf OUT re-export'larida (jadvalga qarang).
- **`alembic/env.py --> models/__init__.py` — zanjir, LEKIN metadata mexanizmi boshqacha (review 1.5).** `Base.metadata` jadvalni **klass DEFINE bo'lganda** oladi, barrel re-export'dan EMAS — barrel trim OUT-table sizishini TO'XTATMAYDI (`models/__init__` `media.py`'ni import qilishi bilanoq `Rating`/`SearchHistory`/`Tag` jadvallari ro'yxatga tushadi). Yechim: core'ga alohida `MetaData` yoki IN-only klass fayllari + metadata assertion; `env.py` tartibi — downstream check.

## Cross-boundary qirralar (IN/SPLIT → OUT) — kesiladigan joylar

Quyidagi qirralar core-candidate modulidan OUT modulga boradi. Har biri ajratish paytida uziladigan "cut" — SPLIT dekuplaji shu qirralarni yo'q qilishdan iborat.

| # | Source (IN/SPLIT) | Target (OUT) | Qirra turi | Kesish usuli |
|---|---|---|---|---|
| 1 | `db/utils/query_utils.py` | `audit_queries.py` | **Audit leak (ildiz)** | `handle_query_exception`/`add_audit_log_transactional`'ni tashla; `get_object_or_none`'ning audit error-path'ini qayta yoz. Faqat `normalize_search_query` 0-coupling ko'chadi. Bu bitta cut `media_q`/`episode_q`/`mediafile_q` transitiv leakini ham davolaydi. |
| 2 | `models/media.py` | `models/system.py` + `associations.py` | Model relationship | `ratings`/`search_history`/`tags` relationship + `Rating`/`SearchHistory`/`Tag` klass ta'riflarini olib tashla; `selectinload(ratings)`+`selectinload(tags)` eager-load'ini uz. |
| 3 | `models/user.py` | `models/system.py` + `models/media.py` | Model relationship | 9 relationship uz — `search_history`/`audit_logs`/`preferences`/`ratings`/`subscriptions`/`transactions`/`notifications`/`user_activities`/`feedbacks`; ozg'in identity qoldir (`search_history` media `SearchHistory`'ga back_populates). |
| 4 | `models/__init__.py` | `models/system.py` | Barrel re-export | Trimmed barrel — faqat IN media/user model'larni re-export qil. |
| 5 | `models/__init__.py` | `models/associations.py` | Barrel re-export | Barreldan `associations` re-export'ini chiqar. |
| 6 | `user_crud_queries.py` | `user_preferences_queries.py` | Query→query | Preferences chaqiruvini identity CRUD'dan ajrat (preferences OUT). |
| 7 | `user_crud_queries.py` | `db/fsm_storage.py` (+ `aiogram StorageKey`) | aiogram FSM plumbing | FSM reset logikasini transport chetiga chiqar; `StorageKey` importini uz. |
| 8 | `schemas/__init__.py` | `schemas/system.py` | Barrel re-export | Trimmed barrel — content/users DTO'larini re-export qil, `system` DTO'larsiz. |
| 9 | `constants/__init__.py` | `constants/cache_keys.py` | Barrel re-export | Barreldan `cache_keys`'ni chiqar. |
| 10 | `constants/__init__.py` | `constants/inline_buttons.py` | Barrel re-export | Transport UI tugma matnini barreldan chiqar. |
| 11 | `constants/__init__.py` | `constants/reply_buttons.py` | Barrel re-export | Transport UI tugma matnini barreldan chiqar. |
| 12 | `constants/__init__.py` | `constants/bot_text_keys/` | Barrel re-export | Barcha bot-text kalit guruhlarini barreldan chiqar. |
| 13 | `core/__init__.py` | `core/security.py` | Barrel re-export | Domain-only aggregator — security'ni chiqar. |
| 14 | `core/__init__.py` | `core/cache` | Barrel re-export | Cache infra'ni chiqar. |
| 15 | `core/__init__.py` | `core/logging_config.py` | Barrel re-export | Observability infra'ni chiqar. |
| 16 | `core/__init__.py` | `core/rate_limiter.py` | Barrel re-export | Transport rate-limiter'ni chiqar. |
| 17 | `core/__init__.py` | `core/integrations.py` | Barrel re-export | Analytics integratsiyasini chiqar. |
| 18 | `core/__init__.py` | `core/tasks/` | Barrel re-export | Scheduler/queue infra'ni chiqar. |

### Non-barrel, "haqiqiy domen" cut'lar

Qirralar #1, #2, #3, #6, #7 — bular oddiy barrel tozalash emas, balki **kod tanasini qayta yozishni** talab qiladigan haqiqiy dekuplaj cut'lari. Qolganlari (#4, #5, #8–#18) — trimmed barrel yozish bilan hal bo'ladi. Ajratish ketma-ketligi: avval **#1 (audit leak)** — chunki u `media_queries`/`episode_queries`/`media_file_queries`/`query_utils`/`user_crud_queries` SPLIT verdiktlarining umumiy ildizi; keyin model cut'lari (#2, #3); so'ng barrel'larni trim qil (#4–#18, namespace re-export uchun). **Diqqat (review 1.5):** barrel trim toza IN-only metadata BERMAYDI — metadata klass-define darajasida; toza baseline uchun core'ga alohida `MetaData` yoki IN-only klass fayllari + `assert core metadata == IN-set` kerak.

### Eslatma: OUT tugunlar grafdan nega chiqarildi

Cross-boundary target'lar (`system.py`, `associations.py`, `audit_queries.py`, `user_preferences_queries.py`, `fsm_storage.py`, `security`, `cache`, `logging_config`, `rate_limiter`, `integrations`, `tasks/`, `cache_keys`, `inline_buttons`, `reply_buttons`, `bot_text_keys/`) yakuniy chegarada OUT. Ular core domen grafining a'zosi emas — faqat kesilishi lozim bo'lgan chekka qirralar sifatida yuqoridagi jadvalda qayd etilgan.
