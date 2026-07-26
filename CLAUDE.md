# Tezkino — Root CLAUDE.md

O'zbek tarjima kinoteatr monorepo. Metodologiya: `docs/superpowers/specs/2026-07-16-tezkino-ai-engineering-setup-design.md` (FROZEN).

## Muhim qoidalar
- Business logic faqat `core/` da (aiogram/FastAPI'dan mustaqil). To'liq: `CONSTITUTION.md`.
- API DB'ga to'g'ridan tegmaydi — query qatlami orqali.
- Sir yozma. Xavfli buyruq ishlatma (`.claude/settings.json` deny).

## Til / matn
- Kod izohlari va commit: inglizcha OK. UI matnlari: o'zbekcha, sentence-case, qisqa.
- Dizayn tokenlari: parchment canvas `#f5f4ed` + terracotta aksent `#c96442`, Newsreader (display) + Manrope (body).
  Qorong'i tema `[data-theme='dark']`; watch ekrani har doim qorong'i. Yagona manba: `docs/design/TEZKINO-DESIGN.md`.
  ⛔ Palitra/tipografika migratsiyasi taklif qilinmaydi — 2026-07-26 da uchta muqobil konsept qurilib
  taqqoslangan va PO uchalasini ham rad etgan (`docs/design/rejected/2026-07-26-dark-canvas-proposal.md`).

## Build / test
- Frontend: `npm run dev` / `npm run build` (Vite).
- Python core: `python3 -m pytest core/tests -q` · `ruff check core/` · `mypy core/ --config-file core/pyproject.toml`.
- Python platform: `python3 -m pytest platform/backend/tests -q` (platform ruff/type gate — bosqichma-bosqich, L4).
- Migratsiya (DB-flexible): core `core/alembic.ini` (`DB_URL`), platform `platform/backend/alembic.ini` (`DATABASE_URL`) — ikki **alohida store** (ADR-004/006). Round-trip testlari SQLite'da; CI'da Postgres ham (enum TYPE). *FTS GIN yo'q — ADR-007 uni substring ILIKE bilan almashtirgan.* Mavjud DB: `alembic stamp head` (batafsil: `docs/knowledge/migration-notes/platform-alembic.md`).
- CI: `.github/workflows/ci.yml` — core (ruff/mypy/pytest) · platform (pytest) · postgres migration round-trip.
- Setup validatori: `python3 scripts/validate_setup.py`.

## Arxitektura (go-forward)
- Platforma = asosiy mahsulot, modulli (`Catalog·Streaming·Bot·MiniApp·Web·FileManager·Admin·API`) umumiy `core/` ustida. Batafsil: `docs/adr/ADR-006-platform-target-architecture.md`. Legacy'ni ko'r-ko'rona ko'chirma — faqat qayta ishlatiladigan mantiqni ajrat; yangi mahsulot xatti-harakati PO tasdig'i bilan.

## Git
- Branch: `feature/<modul>-<task>`. Commit prefiks: `feat|fix|chore|test|docs(<scope>)`.
- Har task pipeline'dan o'tadi (`docs/process/definition-of-done.md`).

## Agentlar
- 9 doimiy agent: `.claude/agents/`. Chegaralar: `docs/ai/agent-matrix.md`.
- Yangi arxitektura g'oyasi → `docs/rfc/` (spec FROZEN).

## Biznes qarorlari (PO gate)
- Mahsulot/biznes qarori (monetizatsiya, narx, promo kod, premium, reklama, referral, to'lov, analytics,
  access-policy, funnel'ga ta'sir qiluvchi UX) — **hech qachon o'zboshimchalik bilan hal qilinmaydi**.
  `/product-council` skill'i ishga tushadi: kengash (6 linza) → trade-off matritsa → tavsiya →
  `AskUserQuestion` (PO qaror qiladi) → ADR → davom. Sof texnik/qaytariladigan qarorlar bundan mustasno.
