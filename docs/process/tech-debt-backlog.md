# Technical Debt Backlog

**Sana:** 2026-07-16 · Yangilandi: 2026-07-17 · Manba: `docs/architecture/audit-sprint-1.md` + ADR-002/003/004/005.
Effort: S (<0.5 kun) · M (0.5–2 kun) · L (2–5 kun) · XL (>5 kun).

## Resolved (Sprint 1.9)
| # | Debt | Qanday hal bo'ldi |
|---|---|---|
| C1 | Dirty working tree | WIP owner qarori bilan baseline commit qilindi (begona ish aralashmadi). |
| C2 | DB-dialect split | Owner "DB-flexible" qarori → core dialect-aware: FTS `ddl_if(postgresql)`, search dialect-explicit (PG FTS / else ILIKE), alembic baseline enum PG-native / else VARCHAR+CHECK. Core endi SQLite'da ishlaydi (`test_db_agnostic.py`, `test_queries_runtime.py`). |
| H2 | WatchProgress ↔ ResumePosition | **Dublikat EMAS** (ADR-005): platform `File`≈core `MediaFile` (storage), `MediaContent` emas. `WatchProgress`(file-resume) ≠ `ResumePosition`(catalog-resume). Qayta ramkalandi. |
| M1 | `auth_version` `users`da | `platform/backend/app/auth_session.py` — `AuthSession` jadval; `auth_version` User'dan ko'chirildi. |
| M4 | Alembic round-trip testi yo'q | `test_migration_roundtrip.py` — real `upgrade→downgrade→upgrade` SQLite'da (dialect-aware baseline; Postgres CI da ham). |

## 🔴 Critical

| # | Debt | Impact | Effort | Risk | Sprint |
|---|---|---|---|---|---|
| C1 | ✅ **Dirty working tree** — `platform/backend` +1043/−715 uncommitted (21 fayl), noma'lum manba | Reversible ish imkonsiz; qaysi versiya "haqiqiy" — noaniq; barcha 1.9+ ishini to'sadi | S (disposition) | Yuqori — commit/stash begona ishni aralashtiradi yoki yo'qotadi | ✅ **RESOLVED 1.9** |
| C2 | ✅ **DB-dialect split** — core Postgres-only (FTS/enum/TABLESAMPLE), platform default SQLite | core platform default DB'da ishlamaydi → integratsiya + regression-test imkonsiz | M (dev'ni Postgres'ga o'tkazish + CI) | Yuqori — noto'g'ri DB'da "yashil" testlar soxta ishonch beradi | ✅ **RESOLVED 1.9** (dialect-aware, DB-flexible) |

## 🟠 High

| # | Debt | Impact | Effort | Risk | Sprint |
|---|---|---|---|---|---|
| H1 | **Duplicated identity** — `core.User`(telegram_id PK) vs `platform.User`(id PK) + FK'lar `users.id`ga | CONSTITUTION §2 buzilishi; ikki manba drift; PK konflikti | L (non-breaking adapter, ADR-004) | Yuqori — noto'g'ri migratsiya jonli FK'larni buzadi | **1.9** |
| H2 | ✅ **WatchProgress ↔ ResumePosition** — dublikat DEB o'ylangan | Resume state ikki joyda; drift; §2 | M (adapter + data migratsiya + retire) | O'rta | ✅ **RESOLVED 1.9** — ADR-005: dublikat emas (turli domen) |
| H3 | **Modul biznes-mantiqi core'da bo'lsin** (ADR-006) — platforma modullari (Catalog…) core'ni chaqirsin; File Manager qayta-ishlatiladigan qismi core'ga | Mantiq takrori/drift; delivery vs domen aralashuvi | L (extract-not-migrate, inkremental) | O'rta — kontrakt saqlansa past | **ADR-006 modullari** (PO tasdig'i bilan) |
| H4 | ✅ **Migration governance** — 2 alohida `Base`, platform'da alembic yo'q | Schema egaligi noaniq; core `users`ni kim yaratadi/migratsiya — hal qilinmagan | M (platform alembic + core externally-managed) | O'rta | ✅ **RESOLVED** — platform alembic baseline + round-trip + `check` (core externally-managed) |
| H4-f | **create_all → alembic startup** — `init_db()` hali `create_all` ishlatadi | Ikki sxema-manba (alembic + create_all) drift qilishi mumkin | S (start'da `alembic upgrade head`) | O'rta — deploy koordinatsiya | Backlog (devops) |

## 🟡 Medium

| # | Debt | Impact | Effort | Risk | Sprint |
|---|---|---|---|---|---|
| M1 | ✅ **`auth_version` `users`da** (auth/session domeni yo'q) | Transport auth konserni identity modelida; core'ga sizish xavfi | S (yangi `auth_session` jadval) | Past | ✅ **RESOLVED 1.9** — `auth_session.py` |
| M2 | **Vendored `patch.py`** — Pyrogram monkeypatch (pyromod/pyropatch copy) | Upstream'dan uzilgan; xavfsizlik/bug fix'lar qo'lda; maintenance | M (upstream lib yoki izolyatsiya) | Past | **2.0** |
| M3 | **Uch Telegram transport** — aiogram (legacy) · Pyrogram (platform) · MTProto (stream-proxy) | Kognitiv yuk; uch xil client; konsolidatsiya foydali | L (baholash + reja) | O'rta | Backlog / RFC |
| M4 | ✅ **Alembic round-trip testi yo'q** — Postgres CI kerak (lokal Postgres yo'q) | up→down→up reversibility (§4) mashina-tekshirilmagan | M (Postgres CI job) | O'rta — reversibility regressiyasi sezilmay qoladi | ✅ **RESOLVED 1.9** — SQLite round-trip test |

## 🟢 Low

| # | Debt | Impact | Effort | Risk | Sprint |
|---|---|---|---|---|---|
| L1 | ✅ **`core/pyproject.toml`da `loguru` — ishlatilmaydi** (stdlib logging ishlatildi) | Noaniq deps ro'yxati | S (pyproject'dan olib tashla) | Yo'q | ✅ **RESOLVED 1.9** |
| L2 | **`resume` unique konstrainti nullable `episode_id` bilan** — Postgres NULL'larni distinct ko'radi | Film (episode NULL) uchun bir user bir contentga bir nechta resume qatori mumkin | S (partial unique index) | Past | **1.9 / 2.x** |
| L3 | ✅ **Legacy repo drift** — `tezkino-legacy` (external ref) core bilan sinxron emas | Kelajakda legacy'ni manba deб ishlatsa chalkashlik | S (legacy'ni "superseded" deb belgila) | Past | ✅ **RESOLVED** — `docs/knowledge/legacy-status.md` |
| L4 | ✅ **Platform ruff debt** — `platform/backend/app` ~23 xato (E402×10, F401×8, E711/E712, F811, F841, F541) | Legacy kod ruff-gate'da emas; reconciliation davomida shovqin | M | ✅ **RESOLVED** — F401/F541 autofix + F841 fix; `platform/backend/ruff.toml` (E711/E712 ORM idiomasi ignore, E402 main/streaming per-file, patch.py vendored exclude); CI'ga platform ruff gate qo'shildi (ADR-006) |

## Audit 2026-07-17 — deferred (batafsil: `docs/architecture/exhaustive-audit-2026-07-17.md`)
Fixed shu sessiya: A (session.py crash, High), B/E (core query dialect/sort), I (constant-time admin), G (WatchProgress race).
Ochiq:
| # | Debt | Sev | Nega deferred |
|---|---|---|---|
| AUD-C | `delete_folder(move_files_to)` ichki papkadagi fayllar targetga emas, root'ga tushadi | Med | Mahsulot xatti-harakati — rekursiv reparent PO tasdig'i bilan |
| AUD-D | `file_count` rekursiv (update) vs to'g'ridan (list/get) — nomuvofiq | Low | Mahsulot qarori: rekursivmi/to'g'ridanmi |
| AUD-F | ✅ FTS (PG stemmed) vs ILIKE (SQLite substring) — divergent | Med | ✅ **RESOLVED** — ADR-007: substring ILIKE barcha dialektda (FTS olib tashlandi), PG'da parity tekshirildi |
| PERF-search | Katta katalogda `ILIKE '%q%'` seq-scan | Low | Opt-in `pg_trgm` trigram GIN indeks (katalog to'lganda; `CREATE EXTENSION` DBA'da) — ADR-007 |
| AUD-C/D | ✅ folder reparent + file_count | Med/Low | ✅ **RESOLVED** — rekursiv reparent + direct count (commit dcb1e4f) |
| AUD-H | `tv.py` breadcrumb N+1 | Low | Ixtiyoriy perf (yuqoriga rekursiv CTE) |
| AUD-J | `core_resume.py` o'lik seam (= ADR-005/drift F1) | Med | Catalog moduli qurilganda ulanadi/retire |

## Umumiy yo'nalish
**Critical (C1, C2) — ✅ hal qilindi** (1.9). Ochiq High: **H1** (identity — ADR-004 fazali unifikatsiya, mirror tayyor), **H3** (dublikat biznes-mantiq — Sprint 2.0/2.1, bot re-scope'ga bog'liq), **H4** (migration governance — platform alembic yo'q, unblocked). Medium/Low ochiq: M2 (vendored patch.py), M3 (uch transport — RFC), L1 (loguru), L2 (resume partial-unique — DB-flexible'da ehtiyot), L3 (legacy superseded). Barchasi ADR-004 + audit'ga bog'langan.
