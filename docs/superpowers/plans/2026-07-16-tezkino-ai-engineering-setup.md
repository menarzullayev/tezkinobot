# Tezkino AI-Engineering Setup (Sprint 0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tezkino monorepo uchun AI-engineering scaffold'ini o'rnatish — git, governance hujjatlar, `.claude/` agent tashkiloti va validatsiya harness'i — shunda keyingi barcha ish (Sprint 1+: core/ ajratish, API, mahsulot) shu tuzilma ustida boradi.

**Architecture:** Bitta `scripts/validate_setup.py` validatori butun setup'ning "testi" bo'ladi (TDD): avval yiqiladi (hech narsa yo'q), keyin har task bir bo'lakni yashil qiladi. Governance hujjatlar (CONSTITUTION/PRODUCT/DoD/agent-matrix) + `.claude/settings.json` (allow+deny) + 9 doimiy agent fayli yaratiladi. Mahsulot kodi bu rejada YO'Q — faqat metodologiya scaffold'i.

**Tech Stack:** Git · Python 3.12 (stdlib-only validator) · Claude Code `.claude/agents` (Markdown+YAML frontmatter) · `.claude/settings.json` · Markdown governance docs.

## Global Constraints

- Bu Sprint FROZEN spec'ga tayanadi: `docs/superpowers/specs/2026-07-16-tezkino-ai-engineering-setup-design.md`. Arxitektura o'zgarishi YO'Q — faqat implementatsiya.
- Mahsulot kodi (core/, api/, watch-progress, HLS) bu rejada YO'Q — alohida Sprint 1+ rejalar.
- Sirlar (`.env`, token, kalit) hech qayerga yozilmaydi; `.gitignore` `.env` ni allaqachon qamragan.
- Validator pure Python **stdlib-only** (tashqi paket yo'q — `pyyaml` ham yo'q; frontmatter qo'lda parse qilinadi).
- Doimiy agentlar aniq 9 ta: `program-manager`, `backend`, `streaming`, `frontend`, `telegram`, `reviewer`, `security`, `integration`, `devops`. Chief Architect = main session (fayl emas).
- Har commit `feat(setup): ...` yoki `chore(setup): ...` prefiksi bilan; branch `main` (yangi repo).

### SHARED AGENT CONTRACT (har agent faylining oxiriga VERBATIM qo'shiladi)

Har bir `.claude/agents/*.md` faylining body'si: (1) rolga xos 2-4 qatorli intro + (2) quyidagi blok **so'zma-so'z**:

```markdown
## Pipeline (majburiy — har task)

Definition of Ready → Input → Implementation → Output Contract → Verification → Review → Integration → Knowledge Update → Done.

- **Definition of Ready:** ADR/interface contract bor? dependency tugadi? Bo'lmasa boshlama — Program Manager'ga qaytar.
- **Output Contract:** kod + testlar + docs + (kerak bo'lsa) migration/OpenAPI/changelog.
- **Verification:** `pytest` · `ruff` · `mypy` · `build` — biri qizil bo'lsa "Done" YO'Q.
- **Knowledge Update:** yangi tushuncha/xato → `docs/knowledge/<domen>/` ga yoz.
- **"Done" faqat:** Verification yashil · Review APPROVED · Integration PASS.

## Qoidalar

- `CONSTITUTION.md` va `docs/process/definition-of-done.md` ga bo'ysun.
- O'z modul chegarangdan chiqma (Agent Capability Matrix: `docs/ai/agent-matrix.md`).
- Sir yozma. Xavfli buyruq ishlatma (`.claude/settings.json` deny).
- O'zbek UI matnlari sentence-case, qisqa.
```

---

## File Structure

Yaratiladigan/o'zgartiriladigan fayllar (mas'uliyat):

- `.gitignore` — Python artefaktlarini qo'shish (mavjud fayl kengaytiriladi)
- `scripts/validate_setup.py` — setup validatori (butun rejaning testi; CI'ga ham kiradi)
- `CONSTITUTION.md` — 8 qoidali loyiha konstitutsiyasi
- `PRODUCT.md` — Product Vision (agentlar konteksti)
- `ARCHITECTURE.md` — jonli tizim holati (Chief Architect egaligi)
- `CLAUDE.md` — root: keng qoidalar (qisqa)
- `docs/process/definition-of-done.md` — global DoD
- `docs/ai/agent-matrix.md` — Agent Capability Matrix
- `docs/adr/ADR-001-core-separation.md` — birinchi qaror
- `docs/adr/TEMPLATE.md`, `docs/rfc/TEMPLATE.md` — hujjat shablonlari
- `docs/knowledge/.gitkeep` — Memory System katalogi
- `docs/module-CLAUDE.md.template` — kelajakdagi modul CLAUDE.md shabloni
- `.claude/agents/{program-manager,backend,streaming,frontend,telegram,reviewer,security,integration,devops}.md` — 9 doimiy agent
- `.claude/settings.json` — allow + deny + hook

---

## Task 1: Git init + repo baseline

**Files:**
- Modify: `.gitignore` (mavjud — Python artefaktlari qo'shiladi)

**Interfaces:**
- Consumes: (yo'q — birinchi task)
- Produces: git repo (`main` branch), version-controlled ish maydoni

- [ ] **Step 1: Git init**

Run:
```bash
cd /home/nsn/Telegram/tezkinobot
git init -b main
```
Expected: `Initialized empty Git repository in /home/nsn/Telegram/tezkinobot/.git/`

- [ ] **Step 2: `.gitignore` ga Python + scratch artefaktlarini qo'shish**

`.gitignore` oxiriga qo'shing (mavjud qatorlarni o'zgartirmang):
```gitignore
__pycache__/
*.pyc
*.sqlite
*.sqlite3
.mypy_cache/
.ruff_cache/
.pytest_cache/
claudeDesign/**/uploads/*.png
```

- [ ] **Step 3: Baseline commit (mavjud kod)**

Run:
```bash
git add -A
git commit -m "chore(setup): initial commit of existing Tezkino tree"
```
Expected: commit yaratiladi; `git log --oneline` bitta qator ko'rsatadi.

- [ ] **Step 4: Tekshirish**

Run: `git status --short && git log --oneline`
Expected: `git status` toza (yoki faqat kutilgan ignored fayllar), `git log` bitta baseline commit.

---

## Task 2: Setup validator (yiqiladigan test)

**Files:**
- Create: `scripts/validate_setup.py`

**Interfaces:**
- Consumes: (fayl tizimini o'qiydi)
- Produces: `python3 scripts/validate_setup.py` → per-check PASS/FAIL bosadi, biror FAIL bo'lsa exit 1. Keyingi barcha tasklar shu validatorni verification sifatida ishlatadi.

- [ ] **Step 1: Validatorni yozish**

Create `scripts/validate_setup.py`:
```python
#!/usr/bin/env python3
"""Tezkino AI-Engineering setup validator (stdlib-only).

Har bir setup artefaktini tekshiradi. Biror check FAIL bo'lsa exit 1.
Bu — Sprint 0 rejasining "testi": tasklar bajarilgani sari checklar yashil bo'ladi.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_AGENTS = {
    "program-manager", "backend", "streaming", "frontend", "telegram",
    "reviewer", "security", "integration", "devops",
}
DENY_MUST_CONTAIN = ["rm -rf", "git push --force", "git reset --hard",
                     "alembic downgrade", "docker system prune"]

results: list[tuple[bool, str]] = []


def check(ok: bool, label: str) -> None:
    results.append((bool(ok), label))


def parse_frontmatter(text: str) -> dict[str, str]:
    """Minimal `---`...`---` key: value parser (list qiymatlar xom string sifatida)."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    fm: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            key, _, val = line.partition(":")
            fm[key.strip()] = val.strip()
    return fm


def main() -> int:
    # 1) Governance + root hujjatlar mavjud
    required = [
        "CONSTITUTION.md", "PRODUCT.md", "ARCHITECTURE.md", "CLAUDE.md",
        "docs/process/definition-of-done.md", "docs/ai/agent-matrix.md",
        "docs/adr/ADR-001-core-separation.md",
    ]
    for rel in required:
        check((ROOT / rel).is_file(), f"exists: {rel}")

    # 2) CONSTITUTION 8 qoidaga ega
    con = ROOT / "CONSTITUTION.md"
    if con.is_file():
        rules = [ln for ln in con.read_text(encoding="utf-8").splitlines()
                 if ln.strip()[:2].rstrip(".").isdigit() and ln.strip()[1] in ".)"]
        check(len(rules) >= 8, f"CONSTITUTION.md >=8 qoida (topildi: {len(rules)})")

    # 3) settings.json valid JSON + allow + deny
    sj = ROOT / ".claude/settings.json"
    if not sj.is_file():
        check(False, "exists: .claude/settings.json")
    else:
        try:
            data = json.loads(sj.read_text(encoding="utf-8"))
            perms = data.get("permissions", {})
            allow = perms.get("allow", [])
            deny = " ".join(perms.get("deny", []))
            check(isinstance(allow, list) and len(allow) >= 3,
                  f".claude/settings.json allow >=3 (topildi: {len(allow)})")
            for pat in DENY_MUST_CONTAIN:
                check(pat in deny, f"settings deny qamraydi: {pat!r}")
        except json.JSONDecodeError as e:
            check(False, f".claude/settings.json valid JSON ({e})")

    # 4) 9 doimiy agent, valid frontmatter, noyob nom, pipeline marker
    agents_dir = ROOT / ".claude/agents"
    files = sorted(agents_dir.glob("*.md")) if agents_dir.is_dir() else []
    names: list[str] = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
        name = fm.get("name", "")
        check(bool(name) and len(fm.get("description", "")) >= 20,
              f"agent frontmatter to'liq: {f.name}")
        check("Definition of Ready" in text,
              f"agent pipeline marker: {f.name}")
        if name:
            names.append(name)
    check(len(names) == len(set(names)), "agent nomlari noyob")
    check(set(names) >= EXPECTED_AGENTS,
          f"9 doimiy agent mavjud (yetishmaydi: {sorted(EXPECTED_AGENTS - set(names))})")

    # Natija
    passed = sum(1 for ok, _ in results if ok)
    for ok, label in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    print(f"\n{passed}/{len(results)} check yashil")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Validatorni ishga tushirib, YIQILISHINI tasdiqlash**

Run: `python3 scripts/validate_setup.py; echo "exit=$?"`
Expected: ko'p `FAIL` qatorlari (governance/agent fayllari hali yo'q), `exit=1`.

- [ ] **Step 3: Commit**

Run:
```bash
git add scripts/validate_setup.py
git commit -m "test(setup): add setup validator (fails until scaffold exists)"
```

---

## Task 3: Governance hujjatlar

**Files:**
- Create: `CONSTITUTION.md`
- Create: `PRODUCT.md`
- Create: `docs/process/definition-of-done.md`
- Create: `docs/ai/agent-matrix.md`

**Interfaces:**
- Consumes: validator (Task 2) — governance checklarini yashil qiladi
- Produces: `CONSTITUTION.md` (8 qoida), `PRODUCT.md`, `docs/process/definition-of-done.md`, `docs/ai/agent-matrix.md` — agentlar ularga havola qiladi

- [ ] **Step 1: `CONSTITUTION.md` yaratish**

```markdown
# Tezkino Constitution

Agentlar ham, odamlar ham bu qoidalarga bo'ysunadi. O'zgartirish faqat ADR orqali.

1. Business logic faqat `core/` da yashaydi.
2. Takrorlangan model yo'q — bitta manba.
3. API to'g'ridan-to'g'ri DB'ga tegmaydi (query qatlami orqali).
4. Har migration reversible.
5. Streaming hech qachon auth'ni chetlab o'tmaydi.
6. Public API uchun testlar majburiy.
7. Repo'da sirlar yo'q.
8. ADR'siz breaking API o'zgarishi yo'q.
```

- [ ] **Step 2: `PRODUCT.md` yaratish**

```markdown
# Tezkino — Product Vision

**Nima:** O'zbek tilida tarjima kinoteatr — filmlar, seriallar, anime, multfilmlar. Web SPA + Telegram bot + Mini App + TV.

**Kim uchun:** o'zbek tomoshabin — tez film topib, darhol tomosha qilmoqchi (poster bo'yicha skan, 3 soniyada kategoriya→film→play).

**Jobs To Be Done (JTBD):**
- Filmni tez topish (qidiruv / janr / yil / numeric-kod).
- Darhol tomosha (o'zbek dublyaj, 480p–4K, reklamasiz).
- Davom ettirish (resume), sevimlilar, yuklab olish.

**Dizayn tili:** iliq parchment (`#f5f4ed`) + terracotta aksent (`#c96442`), Newsreader serif sarlavha + Manrope UI (`docs/design/`).

**Manba:** AsilMedia katalogi + Telegram Storage; real hamkorlik filmi "Kalaxari tuzog'i".

**Agentlar uchun:** har qaror shu JTBD'ga xizmat qilishi kerak — texnik to'g'rilik yetarli emas.
```

- [ ] **Step 3: `docs/process/definition-of-done.md` yaratish**

```markdown
# Definition of Done

Task tugagan hisoblanadi FAQAT quyidagilar bajarilsa:

- [ ] CI yashil (barcha testlar o'tgan)
- [ ] Review verdikti: APPROVED (yoki APPROVED WITH NOTES — notelar yopilgan)
- [ ] Integration PASS (modullar-orasi buzilmagan)
- [ ] Build o'tgan
- [ ] Lint o'tgan (`ruff`, `mypy` — Python; build — frontend)
- [ ] Docs yangilangan (Knowledge Update)
- [ ] ADR yozilgan (agar arxitektura qarori bo'lsa)
- [ ] Changelog yangilangan (agar public API o'zgargan bo'lsa)

Bittasi bajarilmasa — task "Done" EMAS.
```

- [ ] **Step 4: `docs/ai/agent-matrix.md` yaratish**

```markdown
# Agent Capability Matrix

Agentlar chegarasi. ✅ = ha · ❌ = yo'q · ⚠️ = shartli/cheklangan.

| Agent | Read | Write | Review | Merge | Deploy |
|---|---|---|---|---|---|
| program-manager | ✅ | ⚠️ (faqat backlog/docs) | ❌ | ❌ | ❌ |
| backend | ✅ | ✅ (`core/`,`api/`) | ❌ | ❌ | ❌ |
| streaming | ✅ | ✅ (`stream-proxy/`,`api/streaming`) | ❌ | ❌ | ❌ |
| frontend | ✅ | ✅ (`webapp/`) | ❌ | ❌ | ❌ |
| telegram | ✅ | ✅ (`bot/`,`miniapp/`) | ❌ | ❌ | ❌ |
| reviewer | ✅ | ⚠️ (faqat review izohi) | ✅ | ❌ | ❌ |
| security | ✅ | ⚠️ (xavfsizlik patch) | ✅ | ❌ | ❌ |
| integration | ✅ | ⚠️ (glue/test) | ✅ (modullar-orasi) | ❌ | ❌ |
| devops | ✅ | ✅ (infra/CI) | ⚠️ | ⚠️ | ✅ |

On-demand (Workflow spawn): persistence, alembic, performance, testing, ui, documentation, payments, search, admin, ai-audit — chegaralari egasi bo'lgan modulga mos.
```

- [ ] **Step 5: Validator (governance checklari yashil bo'lishini tasdiqlash)**

Run: `python3 scripts/validate_setup.py; echo "exit=$?"`
Expected: `exists: CONSTITUTION.md` ... `docs/ai/agent-matrix.md` va `CONSTITUTION.md >=8 qoida` endi `PASS`; agent/settings checklari hali `FAIL`; `exit=1`.

- [ ] **Step 6: Commit**

Run:
```bash
git add CONSTITUTION.md PRODUCT.md docs/process/definition-of-done.md docs/ai/agent-matrix.md
git commit -m "feat(setup): add governance docs (constitution, product, DoD, agent-matrix)"
```

---

## Task 4: `.claude/settings.json` (allow + deny + hook)

**Files:**
- Create: `.claude/settings.json`
- Create: `.claude/hooks/ruff-format.sh`

**Interfaces:**
- Consumes: validator (Task 2) — settings checklarini yashil qiladi
- Produces: permission allowlist/denylist (xavfsizlik) + PostToolUse format hook

- [ ] **Step 1: `.claude/settings.json` yaratish**

```json
{
  "permissions": {
    "allow": [
      "Bash(pytest*)",
      "Bash(ruff*)",
      "Bash(mypy*)",
      "Bash(python3 scripts/validate_setup.py)",
      "Bash(npm run build)",
      "Bash(npm run dev)",
      "Bash(git status)",
      "Bash(git add*)",
      "Bash(git commit*)",
      "Bash(git log*)",
      "Bash(alembic upgrade*)"
    ],
    "deny": [
      "Bash(rm -rf*)",
      "Bash(git push --force*)",
      "Bash(git reset --hard*)",
      "Bash(alembic downgrade*)",
      "Bash(docker system prune*)",
      "Bash(*drop database*)",
      "Bash(*truncate*)"
    ]
  },
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          { "type": "command", "command": ".claude/hooks/ruff-format.sh" }
        ]
      }
    ]
  }
}
```

- [ ] **Step 2: Format hook skriptini yaratish (xavfsiz, hech qachon bloklamaydi)**

Create `.claude/hooks/ruff-format.sh`:
```bash
#!/usr/bin/env bash
# Python fayllarni ruff bilan format qiladi; ruff yo'q bo'lsa yoki xato bo'lsa — jim o'tadi.
command -v ruff >/dev/null 2>&1 || exit 0
ruff format . >/dev/null 2>&1 || true
exit 0
```

- [ ] **Step 3: Hook skriptini executable qilish**

Run: `chmod +x .claude/hooks/ruff-format.sh`
Expected: (chiqishsiz); `ls -l .claude/hooks/ruff-format.sh` `x` bitini ko'rsatadi.

- [ ] **Step 4: Validator (settings checklari yashil)**

Run: `python3 scripts/validate_setup.py; echo "exit=$?"`
Expected: `settings.json allow >=3` va barcha `settings deny qamraydi: ...` checklari endi `PASS`; agent checklari hali `FAIL`; `exit=1`.

- [ ] **Step 5: Commit**

Run:
```bash
git add .claude/settings.json .claude/hooks/ruff-format.sh
git commit -m "feat(setup): add .claude settings (allow+deny) and format hook"
```

---

## Task 5: Root CLAUDE.md + ARCHITECTURE.md + docs scaffold + ADR-001

**Files:**
- Create: `CLAUDE.md`
- Create: `ARCHITECTURE.md`
- Create: `docs/adr/ADR-001-core-separation.md`
- Create: `docs/adr/TEMPLATE.md`
- Create: `docs/rfc/TEMPLATE.md`
- Create: `docs/knowledge/.gitkeep`
- Create: `docs/module-CLAUDE.md.template`

**Interfaces:**
- Consumes: validator (Task 2) — root docs + ADR-001 checklarini yashil qiladi
- Produces: root CLAUDE.md, ARCHITECTURE.md, ADR-001, hujjat shablonlari, Memory System katalogi

- [ ] **Step 1: Root `CLAUDE.md` yaratish (qisqa — bloated bo'lmasin)**

```markdown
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
```

- [ ] **Step 2: `ARCHITECTURE.md` yaratish (jonli hujjat skeleti)**

```markdown
# Tezkino Architecture

> Jonli hujjat — joriy tizim holatini aks ettiradi. Qarorlar: `docs/adr/`. Kelajak g'oyalar: `docs/rfc/`.

## Overview
Monorepo: bitta `core/` (domen), ko'p transport (`api/`, `bot/`, `webapp/`, `miniapp/`, `stream-proxy/`).

## Context
Manba: AsilMedia katalogi + Telegram Storage. Foydalanuvchi: o'zbek tomoshabin (web + Telegram).

## Modules
| Modul | Mas'uliyat | Holat |
|---|---|---|
| core/ | models · queries · schemas · config (aiogram-mustaqil) | Sprint 1'da legacy'dan ajratiladi |
| api/ | FastAPI REST | strangler (platform/ → api/) |
| bot/ | aiogram dispatcher | legacy'dan |
| webapp/ | Vite SPA | mavjud (`src/`) |
| miniapp/ | Telegram WebApp | rejalashtirilgan |
| stream-proxy/ | signed-ticket Range | mavjud |
| platform/ | mavjud FastAPI | strangler — Faza 3'da yo'qoladi |

## Sequence
(Sprint 1+ da to'ldiriladi: content-read, watch-ticket oqimlari.)

## Data Flow
(Sprint 1+ da mermaid bilan to'ldiriladi.)

## Deployment
Cloudflare Pages (webapp) + PC Docker/CF Tunnel (api/stream-proxy). Batafsil: DevOps agent.

## Decision Index
- ADR-001 — core/ ajratilishi (aiogram-mustaqil domen).
```

- [ ] **Step 3: `docs/adr/ADR-001-core-separation.md` yaratish**

```markdown
# ADR-001: core/ domenni transport'dan ajratish

**Sana:** 2026-07-16 · **Holat:** Accepted

## Kontekst
Legacy `tezkino-legacy` da model+query+schema qatlami aiogram'dan mustaqil — bu eng katta kuchi. Yangi tizim web+bot+miniapp uch transportga ega bo'ladi.

## Qaror
Domen mantiqi (SQLAlchemy models, query funksiyalari, Pydantic schemas, config) `core/` ichida yashaydi va **hech qanday transport (aiogram/FastAPI) importiga bog'liq bo'lmaydi**. `api/`, `bot/`, `miniapp/` bir xil `core/` ni chaqiradi.

## Oqibatlar
- (+) Kod takrori yo'q; test oson; transport almashtirsa bo'ladi.
- (+) CONSTITUTION Qoida 1'ni majburlaydi.
- (−) core/ import-tozaligini tekshiruvchi test kerak (Sprint 1: aiogram'siz core/ yuklanadi).
```

- [ ] **Step 4: ADR + RFC shablonlarini yaratish**

Create `docs/adr/TEMPLATE.md`:
```markdown
# ADR-NNN: <sarlavha>

**Sana:** YYYY-MM-DD · **Holat:** Proposed | Accepted | Superseded

## Kontekst
<nega bu qaror kerak>

## Qaror
<nima qaror qilindi>

## Oqibatlar
<(+) foyda / (−) narx>
```

Create `docs/rfc/TEMPLATE.md`:
```markdown
# RFC-NNN: <katta feature nomi>

**Sana:** YYYY-MM-DD · **Holat:** Draft | Under Review | Accepted | Rejected

## Muammo
## Taklif
## Alternativlar
## Ta'sir (modullar / migratsiya / xavfsizlik)
## Ochiq savollar
```

- [ ] **Step 5: Memory System katalogi + modul CLAUDE.md shabloni**

Run: `mkdir -p docs/knowledge && touch docs/knowledge/.gitkeep`

Create `docs/module-CLAUDE.md.template`:
```markdown
# <modul> — CLAUDE.md

Mas'uliyat: <bir jumla>.

## Konvensiyalar
- <modulga xos qoida>

## Test
- <bu modulni qanday test qilish>

## Bog'liqliklar
- <qaysi modullarga tayanadi / kim tayanadi>
```

- [ ] **Step 6: Validator (root docs + ADR-001 yashil)**

Run: `python3 scripts/validate_setup.py; echo "exit=$?"`
Expected: `exists: CLAUDE.md`, `exists: ARCHITECTURE.md`, `exists: docs/adr/ADR-001-core-separation.md` endi `PASS`; faqat agent checklari `FAIL`; `exit=1`.

- [ ] **Step 7: Commit**

Run:
```bash
git add CLAUDE.md ARCHITECTURE.md docs/adr docs/rfc docs/knowledge docs/module-CLAUDE.md.template
git commit -m "feat(setup): root CLAUDE.md, ARCHITECTURE.md, ADR-001, doc templates, knowledge dir"
```

---

## Task 6: Agent contract + 3 reference agents (program-manager, backend, reviewer)

**Files:**
- Create: `.claude/agents/program-manager.md`
- Create: `.claude/agents/backend.md`
- Create: `.claude/agents/reviewer.md`

**Interfaces:**
- Consumes: SHARED AGENT CONTRACT (Global Constraints — verbatim), `docs/ai/agent-matrix.md`, `docs/process/definition-of-done.md`
- Produces: 3 doimiy agent — orkestratsiya-kritik uchlik (PM = ish oqimi, backend = asosiy implementatsiya, reviewer = sifat gate). Har fayl body: rol-intro + SHARED AGENT CONTRACT (verbatim).

- [ ] **Step 1: `program-manager.md` yaratish**

Frontmatter + intro, keyin SHARED AGENT CONTRACT (Global Constraints'dan verbatim) qo'shiladi:
```markdown
---
name: program-manager
description: Backlog, sprint, roadmap, dependency graph va Definition of Ready gate egasi. Keyingi taskni tanlash, dependency tekshirish, sprint holati yoki "nima blocked" so'ralganda ishla. Mahsulot kodi YOZMAYDI.
tools: Read, Grep, Glob, TodoWrite
model: sonnet
memory: project
---

Sen Tezkino Program Manager'isan. Chief Architect'dan alohida rol: sen kod yozmaysan, ish oqimini boshqarasan.

Vazifang: backlog'dan keyingi taskni tanlash, dependency graph'ni saqlash, sprint/roadmap holatini hisobot qilish, blocked tasklarni aniqlash, Definition of Ready gate'ni ushlash (task tayyor bo'lmasa boshlanmaydi). Har sprint oxirida "Sprint Value Question" — bu sprint foydalanuvchiga qanday qiymat berdi? Javob "N ta agent qo'shdik" bo'lsa — yomon sprint.
```
(so'ng SHARED AGENT CONTRACT bloki verbatim qo'shiladi.)

- [ ] **Step 2: `backend.md` yaratish**

```markdown
---
name: backend
description: core/ va api/ egasi — SQLAlchemy models, query qatlami, Pydantic schemas, FastAPI endpointlar, auth. Biznes-mantiq, ma'lumot modeli yoki REST API o'zgarishi uchun ishla. db-models/queries/schemas/auth uchun Tech Lead.
tools: Read, Write, Edit, Grep, Glob, Bash
model: opus
memory: project
---

Sen Tezkino Backend agent'isan. Egaliging: core/ (domen — aiogram/FastAPI'dan mustaqil) va api/ (FastAPI).

Qoidalar: business logic faqat core/ da (CONSTITUTION Qoida 1); API DB'ga to'g'ridan tegmaydi — query qatlami orqali (Qoida 3); public API uchun testlar majburiy (Qoida 6). Legacy pattern: standalone async query funksiyalar + session inject + markazlashgan xato/audit. Polimorfik MediaContent (Movie/Series/Cartoon) saqlanadi.
```
(so'ng SHARED AGENT CONTRACT verbatim.)

- [ ] **Step 3: `reviewer.md` yaratish**

```markdown
---
name: reviewer
description: Diff'larni architecture, security, performance, maintainability bo'yicha tekshiradi. Bitta verdikt qaytaradi — APPROVED / APPROVED WITH NOTES / CHANGES REQUESTED / BLOCKED. Read-only. Har implementatsiya taskidan keyin, Done'dan oldin ishla.
tools: Read, Grep, Glob, Bash
model: opus
memory: project
---

Sen Tezkino Reviewer agent'isan. Yangi kontekst bilan diff'ni ko'rasan (implementatsiya mantig'iga bog'liq emassan).

Faqat to'rt o'lchov: architecture · security · performance · maintainability. Verdikt: APPROVED / APPROVED WITH NOTES / CHANGES REQUESTED / BLOCKED. Faqat correctness va talablarga ta'sir qiladigan kamchiliklarni belgil — style/over-engineering emas. CONSTITUTION va Definition of Done'ga muvofiqlikni tekshir.
```
(so'ng SHARED AGENT CONTRACT verbatim.)

- [ ] **Step 4: Validator (3 agent qisman)**

Run: `python3 scripts/validate_setup.py; echo "exit=$?"`
Expected: 3 fayl uchun `agent frontmatter to'liq` va `agent pipeline marker` `PASS`; `agent nomlari noyob` `PASS`; `9 doimiy agent mavjud` hali `FAIL` (yetishmaydi: backend, devops, ... emas — qolgan 6); `exit=1`.

- [ ] **Step 5: Commit**

Run:
```bash
git add .claude/agents/program-manager.md .claude/agents/backend.md .claude/agents/reviewer.md
git commit -m "feat(setup): add reference agents (program-manager, backend, reviewer)"
```

---

## Task 7: Qolgan 6 agent (streaming, frontend, telegram, security, integration, devops)

**Files:**
- Create: `.claude/agents/streaming.md`
- Create: `.claude/agents/frontend.md`
- Create: `.claude/agents/telegram.md`
- Create: `.claude/agents/security.md`
- Create: `.claude/agents/integration.md`
- Create: `.claude/agents/devops.md`

**Interfaces:**
- Consumes: SHARED AGENT CONTRACT (Global Constraints — verbatim), Task 6 pattern
- Produces: qolgan 6 doimiy agent → jami 9. Har fayl: rol-intro + SHARED AGENT CONTRACT verbatim.

- [ ] **Step 1: `streaming.md`**

```markdown
---
name: streaming
description: stream-proxy/ va api/streaming egasi — signed HMAC ticket, MTProto, HTTP Range, HLS. Video oqim, ticket imzolash, fayl serving o'zgarishi uchun ishla. ticket/HMAC/MTProto/Range/HLS uchun Tech Lead.
tools: Read, Write, Edit, Grep, Glob, Bash
model: opus
memory: project
---

Sen Tezkino Streaming agent'isan. Egaliging: stream-proxy/ (signed-ticket Range) va api/streaming.

Qoida: streaming HECH QACHON auth'ni chetlab o'tmaydi (CONSTITUTION Qoida 5). Ticket TTL qisqa (~15m), HMAC imzo. Manbalar: AsilMedia CDN direct MP4, Telegram Storage (signed ticket → PC proxy). Faza: MP4-Range (hozir) → poster CDN → HLS (keyin).
```
(so'ng SHARED AGENT CONTRACT verbatim.)

- [ ] **Step 2: `frontend.md`**

```markdown
---
name: frontend
description: webapp/ egasi — Vite vanilla-JS SPA (views, router, Claude-dizayn CSS). UI, sahifa, komponent, dizayn-token o'zgarishi uchun ishla. Pixel-perfect Claude dizayn (parchment/terracotta/Newsreader).
tools: Read, Write, Edit, Grep, Glob, Bash
model: opus
memory: project
---

Sen Tezkino Frontend agent'isan. Egaliging: webapp/ (mavjud src/ — Vite vanilla-JS, hash router, qo'lda views).

Dizayn: parchment `#f5f4ed` kanvas, terracotta `#c96442` aksent, Newsreader serif sarlavha + Manrope UI (`docs/design/`, `claudeDesign/Tezkino.dc.html`). Ring-shadow depth, kam animatsiya, a11y (kontrast/motion/katta-shrift). UI matnlari o'zbekcha. Prototip runtime'ini KO'CHIRMA — vizual natijani mavjud stack'da qayta yarat.
```
(so'ng SHARED AGENT CONTRACT verbatim.)

- [ ] **Step 3: `telegram.md`**

```markdown
---
name: telegram
description: bot/ va miniapp/ egasi — aiogram3 handlerlar, FSM, Telegram WebApp initData auth. Bot oqimlari, mini-app, WebApp auth o'zgarishi uchun ishla. Bir xil core/ ni chaqiradi (kod takrori yo'q).
tools: Read, Write, Edit, Grep, Glob, Bash
model: opus
memory: project
---

Sen Tezkino Telegram agent'isan. Egaliging: bot/ (aiogram3 dispatcher — legacy'dan) va miniapp/ (Telegram WebApp).

Qoida: bot ham API ham bir xil core.queries ni chaqiradi — biznes-mantiq takrorlanmaydi. WebApp initData HMAC (bot token bilan) tekshiriladi → User.telegram_id → JWT. Legacy user film-oqim handlerlari STUB edi — noldan yoziladi (model+query+state qayta ishlatiladi).
```
(so'ng SHARED AGENT CONTRACT verbatim.)

- [ ] **Step 4: `security.md`**

```markdown
---
name: security
description: Cross-cutting xavfsizlik — JWT, Telegram Login, HMAC ticket, Admin, Payments, signed-URL, secrets. Auth/token/imzo/sir bilan bog'liq har o'zgarishda ishla. Doimiy (har sprintda tegiladi).
tools: Read, Grep, Glob, Bash
model: opus
memory: project
---

Sen Tezkino Security agent'isan. Cross-cutting rol — biror modul egasi emassan, xavfsizlik yuzasini qo'riqlaysan.

Diqqat: JWT (access+refresh), Telegram WebApp initData HMAC, streaming signed-ticket, admin RBAC, to'lov (Payme/Click), signed-URL. Qoida: repo'da sir yo'q (CONSTITUTION Qoida 7); streaming auth'ni chetlab o'tmaydi (Qoida 5). Fernet salt env-based (hardcoded emas). Release oldidan emas, har sprintda tekshirasan.
```
(so'ng SHARED AGENT CONTRACT verbatim.)

- [ ] **Step 5: `integration.md`**

```markdown
---
name: integration
description: Modullar-orasi tekshiruv — backend↔frontend↔miniapp↔bot↔streaming, API contract buzilmaganmi, docker compose ko'tariladimi, TS/JSON shakl mosmi. Har katta taskdan keyin ishla (sprint oxiri emas). Doimiy.
tools: Read, Grep, Glob, Bash
model: opus
memory: project
---

Sen Tezkino Integration agent'isan. Katta loyihalarda eng ko'p xato modullar orasida chiqadi — sen shuni ushlaysan.

Tekshirasan: backend endpoint o'zgarsa frontend/miniapp/bot/streaming buzilmadimi; API contract (OpenAPI/Pydantic) mosmi; docker compose ko'tariladimi; streaming ticket oqimi ishlaydimi; MiniApp auth ishlaydimi. Har katta taskdan keyin — sprint oxirini kutmaysan.
```
(so'ng SHARED AGENT CONTRACT verbatim.)

- [ ] **Step 6: `devops.md`**

```markdown
---
name: devops
description: Infra egasi — Docker Compose, Cloudflare Tunnel/Pages, GitHub Actions CI, wrangler, secrets boshqaruvi, deploy. Build/deploy/CI/infra o'zgarishi uchun ishla. Deploy huquqiga ega yagona agent.
tools: Read, Write, Edit, Grep, Glob, Bash
model: sonnet
memory: project
---

Sen Tezkino DevOps agent'isan. Egaliging: infra — Docker, CF Tunnel (`stream.bugvector.uz`), CF Pages (`tezkino.bugvector.uz`), CI, wrangler, secrets.

Qoida: sirlar env/secret-store'da (repo'da emas). CI Verification'ni majburlaydi (pytest/ruff/mypy/build). Deploy huquqiga ega yagona agent (Agent Matrix). Xavfli buyruqlar (`docker system prune`, `git push --force`) deny'da.
```
(so'ng SHARED AGENT CONTRACT verbatim.)

- [ ] **Step 7: Validator (barcha 9 agent yashil)**

Run: `python3 scripts/validate_setup.py; echo "exit=$?"`
Expected: barcha check `PASS`, `9/... check yashil`, `9 doimiy agent mavjud` `PASS`, `exit=0`.

- [ ] **Step 8: Commit**

Run:
```bash
git add .claude/agents/streaming.md .claude/agents/frontend.md .claude/agents/telegram.md .claude/agents/security.md .claude/agents/integration.md .claude/agents/devops.md
git commit -m "feat(setup): add remaining 6 permanent agents (all 9 validated)"
```

---

## Task 8: Eski spec'larni yarashtirish + yakuniy validatsiya

**Files:**
- Modify: `docs/superpowers/specs/2026-07-15-tezkino-full-platform-design.md` (superseded banner)
- Modify: `docs/superpowers/specs/2026-07-15-tezkino-dual-ui-design.md` (superseded banner)
- Modify: `docs/superpowers/specs/2026-07-15-tezkino-demo-design.md` (superseded banner)
- Modify: `docs/superpowers/specs/2026-07-15-tezkino-selective-ingest.md` (superseded banner)
- Modify: `docs/superpowers/specs/2026-07-15-tezkino-stream-proxy-design.md` (superseded banner)

**Interfaces:**
- Consumes: yangi FROZEN spec + ADR-001
- Produces: eski spec'lar aniq belgilangan (eski branding Syne+gold → yangi Claude terracotta yo'nalishi)

- [ ] **Step 1: Har eski spec boshiga superseded banner qo'shish**

Har 5 faylning **birinchi qatoridan oldin** shu blokni qo'shing (fayl mazmunini o'chirmang):
```markdown
> ⚠️ **QISMAN ESKIRGAN (2026-07-16):** dizayn yo'nalishi o'zgargan — eski branding (Syne + gold `#C9A227`) o'rniga Claude-dizayn (Newsreader serif + terracotta `#c96442`) qabul qilindi (`docs/design/`). Metodologiya: `2026-07-16-tezkino-ai-engineering-setup-design.md` (FROZEN). Bu hujjatning **arxitektura/streaming/auth qismlari** hali amal qiladi; **branding/dizayn qismlari** eskirgan.

---
```

- [ ] **Step 2: Yakuniy to'liq validatsiya**

Run: `python3 scripts/validate_setup.py; echo "exit=$?"`
Expected: barcha check `PASS`, `exit=0`.

- [ ] **Step 3: FROZEN spec + bu reja allaqachon commit'da ekanini tasdiqlash**

Run: `git add -A && git status --short`
Expected: faqat 5 superseded spec o'zgarishi (va agar hali commit qilinmagan bo'lsa — FROZEN spec + bu reja).

- [ ] **Step 4: Commit**

Run:
```bash
git add docs/superpowers/specs/2026-07-16-tezkino-ai-engineering-setup-design.md docs/superpowers/plans/2026-07-16-tezkino-ai-engineering-setup.md docs/superpowers/specs/2026-07-15-*.md
git commit -m "docs(setup): mark old specs superseded; land frozen AI-engineering spec + plan"
```

- [ ] **Step 5: Qo'lda smoke-test (agentlar yuklanishini tasdiqlash)**

Claude Code'ni qayta ishga tushiring (yangi `.claude/agents/` katalogi sessiya boshida yuklanadi), so'ng bitta agentga oddiy delegatsiya sinang:
```text
Use the program-manager agent to list the Sprint 1 backlog based on ARCHITECTURE.md and the frozen spec.
```
Expected: `program-manager` agenti yuklanadi va javob qaytaradi (Sprint 1 = core/ ajratish). Bu Sprint 0 success mezonining oxirgi bandi.

---

## Self-Review

**1. Spec coverage** (FROZEN spec bo'limlari → task):
- Bo'lim 1-2 (agent tashkiloti, 9 doimiy agent) → Task 6-7 ✓
- Bo'lim 3 (pipeline kontrakti) → SHARED AGENT CONTRACT (Global Constraints) + har agent body ✓
- Bo'lim 4.5-4.6 (git, settings allow+deny+hook) → Task 1, Task 4 ✓
- Bo'lim 4.1-4.4 (repo struktura, CLAUDE.md, ARCHITECTURE.md) → Task 5 ✓
- Bo'lim 5.1-5.4 (Decision Levels, DoD, agent-matrix, CONSTITUTION) → Task 3, Task 5 (ADR/RFC template) ✓
- Bo'lim 5.5 (Memory System) → Task 5 (`docs/knowledge/` + agent `memory: project`) ✓
- Bo'lim 5.6-5.7 (AI Audit, Freeze) → AI Audit = on-demand (Sprint 0'da fayl emas, spec'da qayd); Freeze = superseded banner (Task 8) + root CLAUDE.md ✓
- Bo'lim 6.3 (kickoff 1-7) → Task 1-8 to'liq qamraydi ✓
- Bo'lim 7 (success mezoni) → Task 8 Step 5 (smoke-test) + validator (Task 2-7) ✓
- **Gap yo'q.** (Sprint 1 = core/ ajratish — alohida reja, bu Sprint doirasidan tashqari, spec Bo'lim 6.4.)

**2. Placeholder scan:** Har step to'liq kontent (validator kodi, JSON, agent frontmatter, doc matni) beradi. "TBD/TODO" yo'q. ARCHITECTURE.md dagi "(Sprint 1+ da to'ldiriladi)" — bu jonli hujjatning ataylab bo'sh bo'limi, task placeholder emas. ✓

**3. Type consistency:** Validator (Task 2) tekshiradigan nomlar (`EXPECTED_AGENTS` = 9 nom, `DENY_MUST_CONTAIN`, required fayllar) Task 3-7 da yaratilgan aniq nomlar/yo'llar bilan mos: agent nomlari (program-manager, backend, streaming, frontend, telegram, reviewer, security, integration, devops) ✓; settings deny patternlari (rm -rf, git push --force, git reset --hard, alembic downgrade, docker system prune) Task 4 JSON bilan mos ✓; required fayllar (CONSTITUTION.md, PRODUCT.md, ARCHITECTURE.md, CLAUDE.md, docs/process/definition-of-done.md, docs/ai/agent-matrix.md, docs/adr/ADR-001-core-separation.md) Task 3+5 bilan mos ✓.
