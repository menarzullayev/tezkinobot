# Sprint 0 — Lessons Learned

**Sana:** 2026-07-16 · **Sprint:** 0 (AI-Engineering setup) · **Natija:** validator 34/34, 8 commit, main lokal.

## Sprint Value Question
> Bu sprint foydalanuvchiga qanday qiymat berdi?

To'g'ridan-to'g'ri **hech qanday** (mahsulot kodi yo'q). Bu **enabler sprint** — keyingi barcha ish tayanadigan scaffold. Foydalanuvchi qiymati Sprint 1'dan boshlanadi (core/ → API → SPA). Bu qabul qilingan istisno; Sprint 1+ da har sprint aniq foydalanuvchi natijasi berishi shart.

## Nima yaxshi ishladi
- **Validator-birinchi (RED→GREEN):** `scripts/validate_setup.py` har taskni tekshirib bordi (1/10 → 34/34). Endi har o'zgarish PASS/FAIL beradi — CI'ga tayyor.
- **Har taskdan keyin commit + verification:** 8 ta mantiqiy commit (chore→test→feat×4→docs), katta bitta commit emas.
- **Freeze intizomi:** spec FROZEN'dan keyin har turda kelgan yangi g'oyalar RFC'ga yo'naltirildi — scope creep to'xtatildi.
- **`.gitignore` tozaligi:** loglar (`*.log`, 160K qator crawl.log) commit'dan chiqarildi.

## Nima ortiqcha/erta bo'lishi mumkin edi (YAGNI)
- Ba'zi scaffold (module-CLAUDE.md template, rfc/TEMPLATE) mahsulotdan oldin yozildi — zararsiz, lekin Sprint 1 real ehtiyojni ko'rsatguncha "bo'sh" turadi.
- Validator faqat **mavjudlikni** tekshiradi, **mazmun to'g'riligini** emas (kelajak yaxshilash — quyida).

## Owner e'tibori kerak
- **`PRODUCT.md` (JTBD/kim-uchun)** Chief Architect tomonidan yozildi — bular mahsulot qarorlari. Owner ko'rib tasdiqlashi/tuzatishi kerak (ayniqsa JTBD prioriteti).

## Agentlar
- 9 doimiy agent yaratildi, lekin **hali real sprintda sinalmagan**. Asl sinov — Sprint 1. O'sha yerda: qaysi agent foydali, qaysi description noaniq, delegatsiya to'g'ri ishlaydimi — aniqlanadi va shu faylga yoziladi.

## Ochiq manual qadam
- **Claude Code restart + smoke-test** (reja Task 8 Step 5): yangi `.claude/agents/` sessiya boshida yuklanadi; `program-manager` ga delegatsiya sinovi Sprint 0 success mezonining oxirgi bandi. Buni owner bajaradi.

## Future RFC candidates (freeze hurmatida park qilingan — spec o'zgarmaydi)
Sprint 1-3 jarayoni sinalgach, real ehtiyojga qarab `docs/rfc/` ga ko'chiriladi:
1. **Extension Decision Tree** — qaysi ehtiyoj → CLAUDE.md / Skill / Subagent / MCP / Hook / Plugin jadvali.
2. **MCP strategiyasi** — Core (GitHub), Dev (Postgres/Docker/Playwright), Ops (Cloudflare/Sentry), Future (Telegram/TMDB/OpenSubtitles).
3. **Skills kutubxonasi** — new-endpoint, new-migration, review-pr, security-audit, release, generate-adr...
4. **Hooks kutubxonasi** — after-edit (ruff→mypy), pre-commit (tests→lint), after-merge (docs/changelog).
5. **Plugin packaging** — Tezkino metodologiyasini bitta plugin (agents+skills+hooks+MCP) sifatida.
6. **Context Budget** — har task: Read→Implement→Summary→Forget qoidasi.
7. **Token Economy** — cheap-model plan → opus review → cheap-model (doimiy opus emas).
8. **AGENTS.md** — AI-tool-neutral agent standarti (CLAUDE.md loyiha uchun, AGENTS.md agentlar uchun).
9. **Product Decision Register (PD-NNN)** — ADR texnik, PD mahsulot qarorlari uchun alohida jurnal.
10. **Validator v2** — mavjudlik emas, **mazmun** tekshiruvi (frontmatter tools valid, description kesishmaydi, CONSTITUTION havolalari tirik).
11. **Three-tier memory** — personal / project / session xotira aniq ajratish.

> Bu ro'yxat **backlog**, majburiyat emas. Har biri o'z RFC'sida asoslanadi. Sprint 1 mahsulot ishidan chalg'itmasin.
