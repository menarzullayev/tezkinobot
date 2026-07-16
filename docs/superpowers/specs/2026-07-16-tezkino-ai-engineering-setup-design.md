# Tezkino — AI-native Software Engineering Operating System — Design

**Date:** 2026-07-16
**Status:** 🧊 **FROZEN** · ✅ Owner tomonidan tasdiqlangan (2026-07-16); o'zgarishlar faqat `docs/rfc/` orqali — Bo'lim 5.7
**Owner:** @menarzullayev
**Chief Architect:** Claude (main session)
**Scope:** Tezkino monorepo (`/home/nsn/Telegram/tezkinobot`) uchun AI-engineering metodologiyasi — agent tashkiloti, jarayon pipeline, repo strategiyasi, boshqaruv hujjatlari.

> Bu hujjat **jarayon dizayni** (qanday quramiz), mahsulot dizayni emas. Mahsulot spec'lari alohida: `2026-07-15-tezkino-full-platform-design.md` va boshqalar (yangi Claude-dizayn + tezkino-legacy topilmasi bilan yarashtiriladi).

### Asosiy prinsip: Tool-agnostic Core + almashtiriladigan Binding

Metodologiya ikki qatlamdan iborat — **vosita almashtirilsa ham yadro o'zgarmaydi**:

| Qatlam | Nima | Vositaga bog'liqmi |
|---|---|---|
| **Process OS (yadro)** | pipeline · CONSTITUTION · Definition of Done · ADR/RFC · Memory System · agent rollari va kontraktlari | ❌ neytral (Codex/Gemini/Cursor'da ham ishlaydi) |
| **Claude Code binding** | `.claude/agents/*.md` · `settings.json` · hooks · skills · slash-commands · worktree | ✅ almashtiriladigan adapter |

> **Architecture completeness ≠ Product progress.** Metodologiya ishlatib takomillashtiriladi, oldindan mukammallashtirilmaydi (Anthropic: *"start conversational, automate patterns later"*). KPI = mahsulot bosqichlari (Bo'lim 7).

---

## 0. Kontekst va maqsad

**Maqsad:** 2026 darajasidagi professional streaming platforma (Telegram bot + Web SPA + Mini App + REST API + Admin + CDN) qurish uchun **ko'p-agentli AI-engineering metodologiyasini** o'rnatish.

**Nima uchun bitta agent yetarli emas:** Tezkino hajmidagi monorepo bitta Claude sessiyasida kontekstni to'ldiradi va sifat pasayadi. Anthropic'ning rasmiy tavsiyasi (Best Practices, Subagents guide, Power-User Tips) — katta loyihalar uchun: subagentlar, worktree izolatsiya, verification, CLAUDE.md ierarxiyasi, va cheklangan sonli yaxshi-chegaralangan rol-agentlar.

**Kalit cheklov (Anthropic):** *"Too many specialist agents — flooding Claude with options makes automatic delegation less reliable. Stick with a handful of well-scoped agents."* → 20-30 tor agent EMAS; ~10 yuqori-darajali doimiy agent + on-demand spawn.

**Mavjud aktivlar:**
- Frontend: Vite vanilla-JS SPA (`src/`), Claude-dizayn handoff (`claudeDesign/` — Newsreader/terracotta), `public/catalog/index.json` (3.3MB).
- Backend (qisman): `platform/backend/app/` FastAPI (routers: auth/files/streaming/tv/public_stream), `stream-proxy/` signed-ticket Range.
- Legacy: `menarzullayev/tezkino-legacy` (GitHub, private) — professional "FastAPI Kinobot", model+query+schema+infra OLTIN, handler/admin STUB.
- Hozir: **git YO'Q, `.claude/` YO'Q, CLAUDE.md YO'Q**. Mavjud 5 eski spec (`docs/superpowers/specs/`, eski branding Syne+gold).

---

## 1. Agent tashkiloti — ierarxiya

```
Owner (@menarzullayev)
      │
Product Vision       (PRODUCT.md — mahsulot nima, kim uchun, JTBD; agentlar buni biladi)
      │
Architecture Vision  (ARCHITECTURE.md — jonli tizim holati)
      │
Chief Architect  (= main session, Claude)
      │   Primary: arxitektura · ADR · design review · task orchestration
      │   Secondary: architecture-level kod (ADR, ARCHITECTURE.md, CLAUDE.md,
      │              interface contract, domain boundary, repo struktura, coding standards)
      │
Program Manager  (doimiy agent — Planner EMAS, alohida rol)
      │   backlog · dependency graph · sprint · roadmap · progress · blocked/next task · DoR gate
      │
──────────────────────────────────────────────
Permanent Agents (.claude/agents/ — 9 fayl)     Workflow Spawn Agents (on-demand)
──────────────────────────────────────────────
      │
Pipeline (har task uchun standart — Bo'lim 3)
      │
Memory System (har sprint → Lessons Learned → docs/knowledge/ — Bo'lim 5.5)
```

**Nega Vision qatlamlari:** AI agentlar mahsulot nimaligini bilmaydi — ular faqat task bajaradi. `PRODUCT.md` (nima/kim/JTBD) va `ARCHITECTURE.md` (joriy tizim) agentlarga kontekst beradi, aks holda ular texnik jihatdan to'g'ri, lekin mahsulot-jihatdan noto'g'ri ishlab chiqadi.

**Tech Lead** — alohida agent EMAS. Har modul-agent o'z sub-modullari uchun Tech Lead vazifasini bajaradi (masalan `backend` → db-models/queries/schemas/auth uchun).

---

## 2. Agent ro'yxati

### 2.1 Doimiy agentlar (10 rol; `.claude/agents/` da 9 fayl — Chief Architect = main session)

| Agent | Modul egaligi | Tech Lead bo'lgan sub-modullar |
|---|---|---|
| **program-manager** | backlog / roadmap / sprint | ish oqimi (DoR gate) |
| **backend** | `core/` + `api/` | db-models, queries, schemas, auth |
| **streaming** | `stream-proxy/` + `api/streaming` | ticket/HMAC, MTProto, Range, HLS |
| **frontend** | `webapp/` (Vite SPA) | views, router, Claude-dizayn CSS |
| **telegram** | `bot/` + `miniapp/` | aiogram handlers, WebApp initData |
| **reviewer** | butun diff | architecture / security / perf / maintainability |
| **security** | cross-cutting | JWT, HMAC, Login, Payments, signed-URL, secrets |
| **integration** | modullar-orasi | backend↔frontend↔miniapp↔bot↔streaming, API contract, compose |
| **devops** | infra | Docker, CF Tunnel/Pages, CI, wrangler |
| **Chief Architect** | (main session) | orkestratsiya — agent-fayl emas |

**Security va Integration doimiy** — har sprintda tegiladi (xavfsizlik kodi va modullar-orasi ta'sir doimiy).

### 2.2 On-demand agentlar (Workflow/Task spawn)

`persistence` (SQLAlchemy/Alembic/Redis/Cache/Repository/Transactions/Locks — Database'dan kengroq) · `alembic` (migratsiya, CASCADE ehtiyot) · `performance` · `testing` · `ui` (pixel-perfect Claude-dizayn) · `documentation` · `payments` (Payme/Click) · `search` (o'zbek FTS) · `admin` (web admin panel) · **`ai-audit`** (har sprint oxirida loyiha sog'lig'i — Bo'lim 5.6)

### 2.3 Kelajak (loyiha boshida shart emas)

`observability` (Prometheus / Grafana / Sentry / OpenTelemetry / logs / metrics / tracing) — production hardening bosqichida qo'shiladi.

---

## 3. Standart pipeline (har agent, har task)

```
Definition of Ready (Program Manager gate)
  ADR bor? · API contract tasdiq? · UI mockup? · dependency tugadi?
      ▼
Input                (PRD + ADR + interface contract + tegishli spec)
      ▼
Implementation       (agent o'z modul chegarasida kod yozadi; mustaqil bo'lsa parallel + worktree)
      ▼
Output Contract      (endpoint + schema + migration + tests + docs + OpenAPI + changelog[public API o'zgarsa])
      ▼
Verification         (MAShINA: pytest · ruff · mypy · build — Testing Agent + CI)
      ▼
Review               (SIFAT: architecture · security · perf · maintainability — Reviewer Agent)
      ▼
Integration          (ULANISH: modullar-orasi ishlaydimi — Integration Agent)
      ▼
Knowledge Update     (ADR / ARCHITECTURE.md / CLAUDE.md / docs / README yangilanadi)
      ▼
Done                 (Program Manager backlog'da yopadi, keyingi task)
```

**Verification ≠ Review** — ikki alohida aktiv bosqich. Verification = mashina tekshiruvi (CI). Review = insoniy-darajadagi sifat qarori.

**Reviewer 4 verdikt** (GitHub PR uslubi):
`APPROVED` · `APPROVED WITH NOTES` · `CHANGES REQUESTED` · `BLOCKED`

Bu pipeline har `.claude/agents/*.md` system-prompt'iga yoziladi — agent "Done" deyishdan oldin Verification+Review+Integration+Knowledge Update'ni talab qiladi.

**Kuchli tomoni:** jarayonni standartlashtiradi, agentlarni emas. Yangi agent ham shu pipeline'da ishlaydi.

---

## 4. Repo strategiyasi, CLAUDE.md, Git

### 4.1 Monorepo struktura (maqsad holati)

```
tezkino/
├── CONSTITUTION.md          ← loyiha konstitutsiyasi (Bo'lim 5.4)
├── PRODUCT.md               ← Product Vision (nima/kim/JTBD — agentlar konteksti)
├── CLAUDE.md                ← Root: keng qoidalar (qisqa)
├── ARCHITECTURE.md          ← jonli hujjat (Chief Architect egaligi)
├── docs/
│   ├── adr/                 ← Level 1 qarorlar (ADR-001...)
│   ├── rfc/                 ← Level 2 katta feature'lar (+ FROZEN spec o'zgarishlari)
│   ├── process/definition-of-done.md
│   ├── ai/agent-matrix.md   ← Agent Capability Matrix
│   ├── knowledge/           ← Memory System: {streaming,jwt,telegram,...}/ + audit/ + metrics/
│   └── superpowers/specs/   ← mahsulot spec'lari
├── .claude/
│   ├── agents/              ← 9 doimiy agent fayl
│   ├── skills/              ← tezkino-workflow, uzbek-i18n
│   ├── commands/            ← /sprint-status, /new-endpoint
│   └── settings.json        ← allowlist + denylist + hooks
├── core/        + CLAUDE.md  ← legacy'dan: models/queries/schemas/config (aiogram-mustaqil)
│   ├── auth/     + CLAUDE.md  (Domain daraja)
│   ├── catalog/  + CLAUDE.md
│   └── streaming/+ CLAUDE.md
├── api/         + CLAUDE.md  ← yangi FastAPI (strangler Faza 2 da platform'dan)
├── bot/         + CLAUDE.md  ← legacy dispatcher (core chaqiradi)
├── webapp/      + CLAUDE.md  ← mavjud Vite SPA
├── miniapp/     + CLAUDE.md  ← Telegram WebApp
├── stream-proxy/+ CLAUDE.md  ← mavjud signed-ticket
└── platform/                 ← mavjud FastAPI (strangler — Faza 3 da yo'qoladi)
```

### 4.2 `platform/` → strangler migration (darhol ko'chirilmaydi)

```
Faza 1:  legacy → core/ ajratiladi;  platform/ o'zgarishsiz core/ dan foydalanadi
Faza 2:  platform/ ichki refactor → api/ (nom o'zgaradi)
Faza 3:  platform/ katalogi yo'qoladi
```
**Nega:** darhol ko'chirish = katta diff, history yo'qoladi, review qiyin, parallel-agent merge conflict. Strangler = past risk.

### 4.3 CLAUDE.md — 3 qatlam ierarxiya

- **Root** — faqat keng qoidalar (build, git branch nomi, "core/ aiogram-mustaqil", "sirlarni yozma", o'zbek UI). **Qisqa** (bloated = e'tiborsiz qoladi).
- **Domain** (`core/auth/`, `core/catalog/`) — domen-darajadagi konvensiyalar.
- **Module** — o'sha modul-agent uchun aniq qoidalar. Claude bola-kataloqni on-demand o'qiydi.

### 4.4 ARCHITECTURE.md — jonli hujjat

Bo'limlar: Overview · Context · Modules · Sequence · Data Flow · Deployment · Decision Index. Har doim **joriy holatni** aks ettiradi. ADR = faqat qarorlarni saqlaydi (o'zgarmas jurnal).

### 4.5 Git workflow

Branch modeli: `main` · `develop` · `release/x.y` · `hotfix/*` · `feature/*` (`release/*` — CD ishlatilsa ixtiyoriy; Android TV/Web/Bot alohida release qilinsa foydali).

- `git init` + `.gitignore` (`.env`, `node_modules`, `dist`, `__pycache__`, `*.sqlite`)
- Branch nomi: `feature/<modul>-<task>`; PR bodiga Reviewer verdikti.
- **Worktree izolatsiya** — parallel agentlar bir vaqtda turli modul yozsa (`isolation: worktree`), fayl to'qnashuvi yo'q.

### 4.6 `.claude/settings.json`

- **Allowlist** (permission prompt kamayadi): `pytest`, `ruff`, `mypy`, `npm run build`, `npm run dev`, `git commit`, `git status`, `alembic upgrade`.
- **Denylist** (hech qachon avtomatik ishlamaydi): `rm -rf`, `drop database`, `truncate`, `alembic downgrade`, `git push --force`, `git reset --hard`, `docker system prune`.
- **Hook** PostToolUse `Edit|Write` → `ruff format` (deterministik).

---

## 5. Boshqaruv hujjatlari (governance)

### 5.1 Architecture Decision Levels

| Daraja | Joy | Misol |
|---|---|---|
| **L1 — ADR** | `docs/adr/` | FastAPI, Postgres, JWT, HLS, CQRS, core/ ajratilishi |
| **L2 — RFC** | `docs/rfc/` | Watch Progress, Recommendation Engine, Offline Download |
| **L3 — Task Notes** | task/PR ichida | endpoint nomi, indeks qo'shish, CSS refactor |

Sabab: 6 oydan keyin `docs/adr/` yuzlab mayda qarorlarga to'lib ketmaydi.

### 5.2 Global Definition of Done — `docs/process/definition-of-done.md`

Task tugagan hisoblanadi faqat: CI yashil · Review APPROVED · Integration PASS · Docs update · ADR (kerak bo'lsa) · Changelog (kerak bo'lsa) · Build o'tgan · Lint o'tgan. Barcha agentlar uchun yagona standart.

### 5.3 Agent Capability Matrix — `docs/ai/agent-matrix.md`

Agentlar chegarasini aniq belgilaydi (Read / Write / Review / Merge / Deploy). Misol:

| Agent | Read | Write | Review | Merge | Deploy |
|---|---|---|---|---|---|
| backend | ✅ | ✅ | ❌ | ❌ | ❌ |
| reviewer | ✅ | ⚠️ | ✅ | ❌ | ❌ |
| security | ✅ | ⚠️ | ✅ | ❌ | ❌ |
| devops | ✅ | ✅ | ⚠️ | ⚠️ | ✅ |

### 5.4 CONSTITUTION.md — loyiha konstitutsiyasi

Agentlar ham, odamlar ham bo'ysunadi:

1. Business logic faqat `core/` da yashaydi.
2. Takrorlangan model yo'q.
3. API to'g'ridan-to'g'ri DB'ga tegmaydi (query qatlami orqali).
4. Har migration reversible.
5. Streaming hech qachon auth'ni chetlab o'tmaydi.
6. Public API uchun testlar majburiy.
7. Repo'da sirlar yo'q.
8. ADR'siz breaking API o'zgarishi yo'q.

### 5.5 Memory System — `docs/knowledge/<domain>/`

Har sprint oxirida **Lessons Learned** yig'iladi → domen bo'yicha bilim bazasiga saqlanadi → keyingi agent shu xatoni takrorlamaydi.

```
Sprint → Lessons Learned → docs/knowledge/{streaming,jwt,telegram,frontend,...}/ → keyingi agent kontekstga oladi
```

**Claude Code'da natively qo'llab-quvvatlanadi:** subagent frontmatter'ida `memory: user|project|local` maydoni (cross-session learning). Doimiy agentlar `memory: project` bilan sozlanadi. Domen-fayllar (`docs/knowledge/streaming/jwt-pitfalls.md` va h.k.) agent Input'iga qo'shiladi.

### 5.6 AI Audit — `ai-audit` agent (har sprint oxirida)

Oddiy code review EMAS — loyiha **sog'lig'ini** tekshiradi (Workflow spawn, tezkino-legacy analizidagidek):

Architecture drift · Dead code · Duplicate logic · Unused APIs · Unused models · Security regression · Performance regression.

Natija → `docs/knowledge/audit/sprint-N.md` + Program Manager backlog'iga tuzatish tasklari.

### 5.7 Architecture Freeze qoidasi

Spec **FROZEN** — arxitektura o'zgarmaydi, faqat quyidagi 3 holatda:

1. **Blocker** (ishni to'sadi)
2. **Production issue**
3. **O'lchanadigan yutuq** (measurable gain)

Barcha yangi arxitektura g'oyalari → `docs/rfc/` ga yoziladi, spec o'zgarmaydi. Aks holda "yana bitta idea → yana bitta agent" cheksiz aylanadi va Sprint 1 hech qachon tugamaydi.

**Architecture Review har sprintda EMAS** — faqat Sprint 3, 6, 10 kabi belgilangan nuqtalarda RFC'lar ko'rib chiqiladi.

---

## 6. Operatsion sikl va kickoff

### 6.1 Kunlik operatsion sikl

```
1. Program Manager  → backlog'dan keyingi task, DoR tekshiradi
2. Chief Architect  → ADR/interface contract (kerak bo'lsa), agentga topshiradi
3. Agent(lar)       → Implementation (mustaqil bo'lsa parallel + worktree)
4. Testing + CI     → Verification
5. Reviewer         → Review (4 verdikt)
6. Integration      → modullar-orasi
7. Chief Architect  → Knowledge Update
8. Program Manager  → Done, keyingi task
```
Workflow skript bilan yarim-avtomatlashadi (tezkino-legacy analizidagidek).

**Metrics capture (bepul signallar):** Workflow har run'da `subagent_tokens` · `agent_count` · `duration` · retry/error sonini qaytaradi. Bularni har sprint `docs/knowledge/metrics/sprint-N.md` ga log qilamiz. **Dashboard/grafik — deferred** (Bo'lim 8); hozir faqat xom signal yig'iladi.

### 6.2 Skills + slash-commands

- `/sprint-status` — PM backlog holati
- `/new-endpoint <name>` — backend agent + pipeline
- `skills/uzbek-i18n` — o'zbek UI matn qoidalari
- `skills/tezkino-workflow` — pipeline bir chaqiruvda

### 6.3 Kickoff ketma-ketligi (qayta tartiblangan — governance avval)

```
1. AI Engineering Specification (bu hujjat) — FROZEN                ← HOZIR
2. Implementation Plan (tezkino-ai-engineering-setup-plan.md)      ← writing-plans
3. Governance hujjatlar: CONSTITUTION.md · PRODUCT.md · definition-of-done.md · agent-matrix.md
4. git init · .claude/settings.json (allow+deny) · hooks
5. Root/Domain/Module CLAUDE.md skeleti · ARCHITECTURE.md · docs/{adr,rfc,knowledge}/
6. 9 doimiy agent fayl (.claude/agents/) — har biri Bo'lim 3 pipeline + `memory: project`
7. Mavjud 5 spec'ni yangi dizayn (Claude terracotta) + legacy topilmasi bilan yarashtirish
```

**Sabab:** arxitektura va boshqaruv hujjatlari tayyor bo'lsa, keyingi barcha implementatsiya ularga tayanadi — qayta ishlash xarajati kamayadi.

### 6.4 Birinchi ish-sprintlari (setup tugagach)

```
Sprint 1 — core/ ajratish (Backend + Persistence, strangler Faza 1):
  → legacy'dan core/ (models+queries+schemas+config) ko'chir
  → aiogram-mustaqillikni tasdiqla (import testi: aiogram'siz core/ yuklanadi)
  → platform/ o'zgarishsiz core/ dan foydalanadi
```

---

## 7. Success mezoni — KPI = mahsulot bosqichlari

**Architecture success = Product milestones** (metodologiya emas, mahsulot rivoji o'lchanadi):

| Bosqich | Mahsulot natijasi |
|---|---|
| **Sprint 0** | Setup: 9 agent + governance hujjatlar + git + CLAUDE.md ierarxiya tayyor |
| **Sprint 1** | `core/` legacy'dan ajraldi (aiogram-mustaqil, import testi yashil) |
| **Sprint 2** | `GET /content/{numeric_id}` API ishlaydi (to'liq pipeline'dan o'tgan) |
| **Sprint 3** | SPA real API orqali katalog ko'rsatadi (static index.json emas) |
| **Sprint 4** | Telegram Bot bir xil `core/` orqali ishlaydi (kod takrori yo'q) |

**Sprint Value Question (majburiy PM rituali)** — har sprint oxirida bitta savol: *"Bu sprint foydalanuvchiga qanday qiymat berdi?"* Javob "yana N ta agent qo'shdik" bo'lsa — yomon sprint. Javob "endi foydalanuvchi filmni API orqali ko'ra oladi" bo'lsa — yaxshi sprint. Output emas, **outcome** o'lchanadi.

Setup (Sprint 0) muvaffaqiyat mezoni:

- [ ] `.claude/agents/` da 9 doimiy agent, har biri aniq kesishmaydigan `description` + Bo'lim 3 pipeline kontrakti bilan.
- [ ] CONSTITUTION.md · definition-of-done.md · agent-matrix.md mavjud va agentlar ularga havola qiladi.
- [ ] Root + Domain + Module CLAUDE.md ierarxiyasi ishlaydi.
- [ ] git init + allowlist/denylist + hook — permission-friction past, xavfli buyruqlar bloklangan.
- [ ] Bitta sinov-task (masalan `GET /content/{numeric_id}`) to'liq pipeline'dan (DoR→Done) o'tadi.

---

## 8. Doiradan tashqari / kechiktirilgan (deferred hooks)

**Kechiktirilgan (hook dizayn qilingan, mashina keyin — real ehtiyojga qarab):**
- **AI Metrics dashboard** — xom signal (token/duration/retry) Sprint 0'dan yig'iladi, lekin grafik/dashboard mahsulot qurilgach.
- **Knowledge Graph** (module dependency) — hozircha `ARCHITECTURE.md` mermaid (Modules + Data Flow) qoplaydi.
- **Agent analytics / performance dashboard** — metrics yetarli hajmga yetgach.

**Bu spec doirasidan tashqari:**
- Mahsulot xususiyatlari implementatsiyasi (watch-progress, HLS, admin panel) — alohida spec/plan.
- `observability` agent (Prometheus/Grafana/OTel) — production hardening.
- Android TV / Mini App to'liq qurilishi — keyingi sprintlar.

---

## Bog'liq hujjatlar

- Mahsulot: `2026-07-15-tezkino-full-platform-design.md` (yarashtiriladi)
- Dizayn tili: `docs/design/claude-reference-DESIGN.md`, `docs/design/TEZKINO-DESIGN.md`
- Legacy backend analizi: sessiya xotirasi (`tezkino-project` memory)
