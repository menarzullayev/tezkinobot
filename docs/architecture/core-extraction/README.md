# core-extraction — Sprint 1 boundary analiz artefaktlari

Bu katalog Sprint 1 Task 1 (`core/` ajratish chegarasi) analiz chiqishlarini saqlaydi:

| Artefakt | Task | Ta'rif |
|---|---|---|
| `boundary-map.md` | 1.1 | legacy modul/entity → IN/OUT tasnifi (sabab bilan) |
| `dependency-graph.md` | 1.2 | domen bog'liqliklari (nima nimaga tayanadi) |
| `import-graph.md` | 1.3 | transport (aiogram/FastAPI) importlari qayerda; core nomzodlari toza-emasmi |
| `risk-analysis.md` | 1.4 | ajratishda nima uziladi, migratsiya riski, reversibility |

## Write-scope qarori (Chief Architect, 2026-07-16)

Bu artefaktlar **mahsulot kodi emas — hujjat**. Shuning uchun:
- Analiz agentlari (backend va b.) legacy'ni **faqat o'qiydi** va topilmalarni structured qaytaradi.
- Artefaktni **Chief Architect / orchestrator yozadi va commit qiladi**.
- Shu bilan agent-matrix'dagi backend write-scope (`core/`, `api/`) buzilmaydi.
- Review: **reviewer** (Task 1.5), so'ng ADR-002 → Accepted (Task 1.6).

Langar: [ADR-002](../../adr/ADR-002-core-extraction-boundary.md) + product-owner tasdiqlagan 3 JTBD scope.
