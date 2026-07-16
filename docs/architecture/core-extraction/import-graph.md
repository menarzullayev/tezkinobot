# import-graph.md — Transport importlari core-candidate fayllarda

> **Manba (READ-ONLY):** `/home/nsn/Telegram/tezkino-legacy`
> **Tekshirish usuli:** `grep -rn -E "^\s*(from|import)\s+(aiogram|fastapi)" /home/nsn/Telegram/tezkino-legacy/app` + har bir topilgan fayl `Read` bilan qo'lda ko'rildi.
> **Ta'rif:** *core-candidate* = inventardagi `candidate` qiymati **IN**, **SPLIT** yoki **UNSURE** bo'lgan fayllar (ya'ni to'liq yoki qisman `core/` ga ko'chishi mumkin bo'lganlar). `OUT` fayllar transport/infra qatlamida qoladi, ulardagi aiogram importlari kutilgan holat, shu bois bu jadvalga kirmaydi.

## 1. Transport import qiluvchi core-candidate fayllar

Butun `app/` bo'yicha qayta grep qilindi. `fastapi` faqat bitta joyda uchraydi — `app/main.py` (transport entrypoint, core-candidate emas). Barcha boshqa transport importlari `aiogram`. Core-candidate fayllar orasidan **atigi ikkitasi** transport import qiladi:

| Fayl (absolute path) | candidate | Import qilingan simvollar (verified line) | Import turi | IN/SPLIT ta'siri |
|---|---|---|---|---|
| `/home/nsn/Telegram/tezkino-legacy/app/db/queries/user_crud_queries.py` | **SPLIT** | `aiogram.fsm.storage.base.StorageKey` (L259) — funksiya ichida, lazy import; `CustomSQLAlchemyStorage` + `StorageKey` orqali GDPR delete/anonymize paytida FSM holatini reset qiladi (L257–263) | Lazy / funksiya-ichi (top-level emas) | **SPLIT** — `resume`/`favorites` uchun kerak bo'lgan User identity CRUD (add/upsert/get/status/language) `core/` ga toza ko'chadi; faqat FSM-reset bo'lagi (aiogram + `app.db.fsm_storage`) transport/infra tomonda qoladi. Import purity buzilishi lokal va oson ajraladi. |
| `/home/nsn/Telegram/tezkino-legacy/app/handlers/users/deep_linking.py` | **SPLIT** | `aiogram.Router`, `aiogram.Bot` (L4); `aiogram.types.Message`, `CallbackQuery`, `User as AiogramUser` (L5); `aiogram.fsm.context.FSMContext` (L6) | Top-level, chuqur bog'langan | **SPLIT** — yagona core-qiymatli qism `get_media_content_by_numeric_id(session, numeric_id)` chaqiruvi (L87), ya'ni `find` JTBD. Qolgani (Router, Bot yuborish `edit_or_send_message`, FSMContext, event obyektlari) sof transport. Core logikasi "numeric_id → MediaContent" sifatida ajratilishi kerak; handler o'zi transport qatlamida qoladi. |

### Toza (transport-siz) core-candidate fayllar — tasdiqlangan

Muhim ijobiy natija: **barcha `IN` nomzodlar transport-toza**. Grep quyidagilarda `aiogram`/`fastapi` importini **topmadi** (import purity allaqachon bajarilgan):

- Modellar: `app/db/models/base.py`, `associations.py`, `media.py`, `user.py`, `enums.py`
- Querylar: `media_queries.py`, `episode_queries.py`, `media_file_queries.py`, `tag_queries.py`, `search_history_queries.py` va `query_utils.py`
- Schemalar: `app/core/schemas/_base.py`, `content.py`, `users.py`
- Konstantalar: `app/core/constants/base_enums.py`, `general.py`
- Infra: `app/db/session.py`, `app/db/__init__.py`, `app/config/settings.py`, `alembic/env.py`
- Exceptions: `app/core/exceptions.py`

Ya'ni `SearchHistory`/`Rating`/`MediaContent` ORM qatlami va query qatlami aiogram'ga bog'lanmagan — bu ADR-001'ga muvofiq `core/` ga migratsiyani soddalashtiradi.

## 2. ADR-001 import-purity ta'siri

ADR-001 (`docs/adr/`) va CONSTITUTION qoidasi: **`core/` aiogram/FastAPI'dan mutlaqo mustaqil bo'lishi shart** ("Business logic faqat `core/` da"). Bundan kelib chiqadigan xulosalar:

1. **Bloklovchi buzilish yo'q, faqat ikkita SPLIT chegara-holati bor.** Migratsiyaga to'sqinlik qiladigan chuqur, top-level transport bog'lanishi core-candidate fayllarda uchramaydi. Yagona top-level transport importi `deep_linking.py` da, u esa handler (SPLIT), transport qatlamiga tegishli — core qismi allaqachon toza query chaqiruvi.
2. **`user_crud_queries.py` import purity qoidasini texnik jihatdan buzadi**, lekin buzilish funksiya-ichi lazy import (`StorageKey`) va bitta non-goal bo'lakka (FSM reset / GDPR) tegishli. `core/` versiyasi bu satrlarni tashlab, transport-toza User CRUD sifatida ko'chishi mumkin — ADR-001'ni buzmasdan.
3. **Import purity linteri (`ruff`/`import-linter`) uchun mo'ljal:** `core/` paketiga `aiogram*` va `fastapi*` importlarini butunlay taqiqlovchi qatlam qoidasi qo'yilsa, migratsiya qilingan fayllar avtomatik o'tadi; faqat yuqoridagi ikki fayl migratsiyadan oldin qayta ishlanishi kerak.
4. **`app.db.fsm_storage` — poison edge.** Bu OUT (aiogram `BaseStorage`). Har qanday core fayl unga bog'lansa, purity buziladi. Hozir faqat `user_crud_queries.py` unga (lazy) bog'lanadi; core migratsiyasida bu edge uzilishi shart.

## 3. Talab qilinadigan decoupling ro'yxati (core migratsiyasidan oldin)

1. **`user_crud_queries.py` — FSM-reset ajratish.** L257–263 dagi FSM-reset blokini (`CustomSQLAlchemyStorage`, `StorageKey`, `AsyncSessionLocal`) `delete_or_anonymize_user`dan chiqarib, transport/infra qatlamidagi alohida "post-delete cleanup" hook'iga ko'chirish. Core query faqat DB o'chirish/anonimlashtirishni bajaradi; aiogram importi core'dan yo'qoladi.
2. **`deep_linking.py` — core resolveni ajratish.** "numeric payload → `MediaContent`" logikasini (`get_media_content_by_numeric_id` ustidagi int-parse + lookup) transport-siz core funksiyaga (masalan `resolve_media_by_numeric_id(session, raw: str) -> MediaContent | None`) chiqarish. Router/Bot/FSMContext/`edit_or_send_message` bilan ishlash handlerda (transport) qoladi va shu core funksiyani chaqiradi.
3. **`fsm_storage` edge'ni uzish.** Core query qatlamining hech bir migratsiya qilinadigan fayli `app.db.fsm_storage`ga bog'lanmasligini import-linter qoidasi bilan ta'minlash (hozircha yagona iste'molchi — 1-punktdagi user_crud bloki).
4. **`main.py` (fastapi) va handler/middleware qatlamini core'dan tashqarida ushlab turish.** Bu fayllar core-candidate emas; migratsiyada ular transport qatlamida qoladi, `core/` ga import qilinmaydi (bir tomonlama bog'lanish: transport → core, hech qachon aksincha).
5. **Import-purity guard'ni CI'ga qo'shish.** `core/` ichida `aiogram`/`fastapi` importini taqiqlovchi qoida (ruff `flake8-tidy-imports` banned-api yoki `import-linter` contract) — 1 va 2-punktlar bajarilgach yashil bo'ladi va regressiyani oldini oladi.
