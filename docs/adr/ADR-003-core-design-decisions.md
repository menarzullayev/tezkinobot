# ADR-003: Sprint 1 core extraction — binding design decisions (MetaData / Entitlement / users)

**Sana:** 2026-07-16 · **Holat:** Accepted

> ADR-002 (Accepted) ochiq savollarini (Metadata / CanWatch / users egaligi) **hal qiladi** va ADR-002 §Qaror'dagi
> `CanWatch(movie)` seam bandini **SUPERSEDE qiladi**. ADR-002 immutabl qoladi; bu ADR follow-on qaror yozuvi.

## Kontekst
ADR-002 core/ chegarasini belgiladi va 3 dizayn-qarorini 1.7'ga qoldirdi. Product+arxitektura egasi 2026-07-16'da
uchalasini qotirdi. 4-agentli validatsiya (legacy `/home/nsn/Telegram/tezkino-legacy` + `platform/backend`ga qarshi,
`file:line` bilan) izchillikni tasdiqladi: uch qaror **to'plam sifatida izchil** — butun tension core ichida emas,
`platform` seam'ida.

## Qaror 1 — Metadata: core o'z registry'si
core/ o'z `DeclarativeBase`/`MetaData`'sini DEFINE qiladi (`core/db/models/base.py`), legacy shared `Base`
(`app/db/models/base.py:10`) va `platform/backend` Base (`database.py:37`) dan mustaqil. IN modellar (MediaContent,
Movie, Series, Cartoon, MediaFile, Episode, ozg'in User) + net-new favorites/resume shu core Base'ni meros oladi →
import paytida core.metadata'ga tushadi. `alembic/env.py` `target_metadata = <core Base>.metadata` (legacy Base emas).

**Shartsiz (A tanlovidan qat'i nazar) — "A yoki B" emas, "A + quyidagilar":**
- core model fayllari OUT klasslarni (`Rating`, `SearchHistory`, `Tag`, `UserPreferences`) **jismonan** olib tashlaydi;
- OUT relationship string'lar strip qilinadi (`MediaContent.ratings`/`search_history`/`tags` — `media.py:58-63`;
  User'ning 9 relationship'i — `user.py:49-58`) — aks holda `configure_mappers()` dangling `back_populates`da sinadi.

`IN_TABLES = {mediacontent, movies, series, cartoons, media_files, episodes, users, favorites, resume}`.

**Guardrail DoD (uchalasi majburiy):** `assert set(Base.metadata.tables) == IN_TABLES` · `configure_mappers()`
import-purity · `upgrade→downgrade→upgrade` round-trip (enum DROP TYPE'ni qamraydi). FTS funksional GIN indeks +
enum DROP TYPE baseline'ga **qo'lda** yoziladi (autogenerate ularni chiqarmaydi).

## Qaror 2 — Entitlement: API-layer port (`CanWatch` seam SUPERSEDED)
core/ sof content-serving; **entitlement yuzasi umuman yo'q** — port ham, `allow-all` stub ham, abstrakt metod ham emas.
Oqim: `API → EntitlementService → core`. `EntitlementService` (platform/backend) platform-owned payment/channel/JWT
ma'lumoti bilan kirishni core'ni chaqirishdan OLDIN hal qiladi. core payment/JWT/subscription/channel-gating bilmaydi.

- Bu ADR-002'ning "core `CanWatch(movie)` seam ochadi" invariantini SUPERSEDE qiladi.
- Vokabulyar: `CanWatch` → **`EntitlementService`** (API-layer). "allow-all" — API qatlamining trivial xatti-harakati.
- Verified: legacy'da **0 ta** entitlement kod (seam har doim net-new edi); platform as-built API-layer'da gate qiladi
  (`streaming.py:49/126` JWT `Depends`, `public_stream.py:75/83` HMAC ticket). Legacy gate'lar (`channel_queries`,
  `payment_queries`, `SubscriptionFilter`) OUT bo'lib qoladi.

## Qaror 3 — users egaligi: core (Preferences OUT)
`users` jadvali + foydalanuvchi-progressi core'ga tegishli. core `User` (PK = `telegram_id`, legacy mos), `Favorites`,
`Resume` DEFINE qiladi va baseline'da `users` + net-new favorites/resume **yaratadi/migratsiya qiladi**.
`platform/backend` faqat **autentifikatsiya** (JWT/session/OAuth/Telegram Login) saqlaydi va o'z `User`ini DEFINE
qilmaydi — core.users'ga FK.

- CONSTITUTION §2 ("bitta manba") tiklanadi; AuditMixin FK (`base.py:28-29` → `users.telegram_id`) core.metadata
  ichida resolve bo'ladi (users-ownership HIGH riskini yopadi).
- **Preferences OUT (egа tasdig'i 2026-07-16):** `UserPreferences` non-goal bo'lib qoladi
  (`preferred_language`/`timezone`/`notifications_enabled`/`welcome_variant` — birortasi IN JTBD'ga xizmat qilmaydi;
  notifications + welcome_variant o'zlari non-goal). Diagrammadagi "Preferences" ≈ resume/favorites progress state.

## Platform reconciliation (1.7 impl oqibatlari — default yechim bilan)
D3 `platform/backend`da (verified) uch ishni keltiradi:
- `platform/models.py:21` lokal `User` (id-PK) → olib tashlanadi, core.users (`telegram_id`-PK) ga reference;
  platform FK'lari (`folders`/`files`/`watch_progress` → `users.id`) qayta yo'naltiriladi.
- `auth_version` (JWT revocation, `models.py:33`, `auth.py`da iste'mol) → **platform auth/session jadvaliga**
  (`telegram_id` FK → core.users); core'ga sizmaydi (ADR-001).
- `WatchProgress` (`models.py:140`) core resume'ni takrorlaydi → **retire** (§2).
- Cross-registry FK: core `users` yaratadi; platform migratsiyasi uni "mavjud" deб ko'radi (autogenerate'dan chiqariladi).

## Oqibatlar
- (+) core schema root aniq (9 jadval), platform ORM config'iga bog'liq emas, entitlement kontrakti core'dan chiqdi.
- (+) ADR-002'ning 3 ochiq savoli yopildi; payment/transport-mustaqillik invariantlari mustahkamlandi.
- (−) Platform reconciliation (User/WatchProgress dedup, FK re-point, auth_version) — Sprint 1 impl ishi (1.7 reja).
- (−) Baseline'da FTS indeks + enum DROP TYPE qo'lda; 3 metadata gate DoD'ga qo'shiladi.
