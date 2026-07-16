# Technical Debt Backlog

**Sana:** 2026-07-16 · Manba: `docs/architecture/audit-sprint-1.md` + ADR-002/003/004. **Klassifikatsiya + tavsiya; fixes yo'q.**
Effort: S (<0.5 kun) · M (0.5–2 kun) · L (2–5 kun) · XL (>5 kun).

## 🔴 Critical

| # | Debt | Impact | Effort | Risk | Sprint |
|---|---|---|---|---|---|
| C1 | **Dirty working tree** — `platform/backend` +1043/−715 uncommitted (21 fayl), noma'lum manba | Reversible ish imkonsiz; qaysi versiya "haqiqiy" — noaniq; barcha 1.9+ ishini to'sadi | S (disposition) | Yuqori — commit/stash begona ishni aralashtiradi yoki yo'qotadi | **1.9-oldi (darhol)** |
| C2 | **DB-dialect split** — core Postgres-only (FTS/enum/TABLESAMPLE), platform default SQLite | core platform default DB'da ishlamaydi → integratsiya + regression-test imkonsiz | M (dev'ni Postgres'ga o'tkazish + CI) | Yuqori — noto'g'ri DB'da "yashil" testlar soxta ishonch beradi | **1.9** |

## 🟠 High

| # | Debt | Impact | Effort | Risk | Sprint |
|---|---|---|---|---|---|
| H1 | **Duplicated identity** — `core.User`(telegram_id PK) vs `platform.User`(id PK) + FK'lar `users.id`ga | CONSTITUTION §2 buzilishi; ikki manba drift; PK konflikti | L (non-breaking adapter, ADR-004) | Yuqori — noto'g'ri migratsiya jonli FK'larni buzadi | **1.9** |
| H2 | **WatchProgress ↔ ResumePosition dublikati** | Resume state ikki joyda; drift; §2 | M (adapter + data migratsiya + retire) | O'rta | **1.9** |
| H3 | **Duplicated business logic** — platform routers/services/`bot.py` o'z query'lari (core'ni chaqirmaydi) | find/watch mantiqi 3 joyda; tuzatish 3x; xatti-harakat drift | L (platformni core'ga o'tkazish) | O'rta — kontrakt saqlansa past | **2.0 / 2.1** |
| H4 | **Migration governance** — 2 alohida `Base`, platform'da alembic yo'q | Schema egaligi noaniq; core `users`ni kim yaratadi/migratsiya — hal qilinmagan | M (platform alembic + core externally-managed) | O'rta | **1.9** |

## 🟡 Medium

| # | Debt | Impact | Effort | Risk | Sprint |
|---|---|---|---|---|---|
| M1 | **`auth_version` `users`da** (auth/session domeni yo'q) | Transport auth konserni identity modelida; core'ga sizish xavfi | S (yangi `auth_session` jadval) | Past | **1.9** |
| M2 | **Vendored `patch.py`** — Pyrogram monkeypatch (pyromod/pyropatch copy) | Upstream'dan uzilgan; xavfsizlik/bug fix'lar qo'lda; maintenance | M (upstream lib yoki izolyatsiya) | Past | **2.0** |
| M3 | **Uch Telegram transport** — aiogram (legacy) · Pyrogram (platform) · MTProto (stream-proxy) | Kognitiv yuk; uch xil client; konsolidatsiya foydali | L (baholash + reja) | O'rta | Backlog / RFC |
| M4 | **Alembic round-trip testi yo'q** — Postgres CI kerak (lokal Postgres yo'q) | up→down→up reversibility (§4) mashina-tekshirilmagan | M (Postgres CI job) | O'rta — reversibility regressiyasi sezilmay qoladi | **1.9 / CI** |

## 🟢 Low

| # | Debt | Impact | Effort | Risk | Sprint |
|---|---|---|---|---|---|
| L1 | **`core/pyproject.toml`da `loguru` — ishlatilmaydi** (stdlib logging ishlatildi) | Noaniq deps ro'yxati | S (pyproject'dan olib tashla) | Yo'q | Backlog |
| L2 | **`resume` unique konstrainti nullable `episode_id` bilan** — Postgres NULL'larni distinct ko'radi | Film (episode NULL) uchun bir user bir contentga bir nechta resume qatori mumkin | S (partial unique index) | Past | **1.9 / 2.x** |
| L3 | **Legacy repo drift** — `tezkino-legacy` (external ref) core bilan sinxron emas | Kelajakda legacy'ni manba deб ishlatsa chalkashlik | S (legacy'ni "superseded" deb belgila) | Past | Backlog |

## Umumiy yo'nalish
Critical (C1, C2) — **1.9'dan oldin/boshida** hal qilinmasa qolgan hech narsa xavfsiz bosnew'lanmaydi. High (H1–H4) — Sprint 1.9/2.0/2.1 asosiy ishi. Medium/Low — reja/backlog. Barchasi ADR-004 + audit'ga bog'langan.
