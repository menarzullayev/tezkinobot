# Tezkino — Root CLAUDE.md

O'zbek tarjima kinoteatr monorepo. Metodologiya: `docs/superpowers/specs/2026-07-16-tezkino-ai-engineering-setup-design.md` (FROZEN).

## Muhim qoidalar
- Business logic faqat `core/` da (aiogram/FastAPI'dan mustaqil). To'liq: `CONSTITUTION.md`.
- API DB'ga to'g'ridan tegmaydi — query qatlami orqali.
- Sir yozma. Xavfli buyruq ishlatma (`.claude/settings.json` deny).

## Til / matn
- Kod izohlari va commit: inglizcha OK. UI matnlari: o'zbekcha, sentence-case, qisqa.
- Dizayn tokenlari: parchment `#f5f4ed` + terracotta `#c96442`, Newsreader serif + Manrope (`docs/design/`).

## Build / test
- Frontend: `npm run dev` / `npm run build` (Vite).
- Python (core/api — Sprint 1+): `pytest` · `ruff check` · `mypy`.
- Setup validatori: `python3 scripts/validate_setup.py`.

## Git
- Branch: `feature/<modul>-<task>`. Commit prefiks: `feat|fix|chore|test|docs(<scope>)`.
- Har task pipeline'dan o'tadi (`docs/process/definition-of-done.md`).

## Agentlar
- 9 doimiy agent: `.claude/agents/`. Chegaralar: `docs/ai/agent-matrix.md`.
- Yangi arxitektura g'oyasi → `docs/rfc/` (spec FROZEN).
