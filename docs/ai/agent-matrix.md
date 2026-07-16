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
