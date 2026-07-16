# core/ — Tezkino domain core

Legacy `tezkino-legacy` dan ajratilgan biznes-mantiq (Sprint 1.8). Transport-mustaqil:
`aiogram`/`fastapi` import qilmaydi (ADR-001). Iste'molchilar (`platform/backend`, bot) bir tomonlama chaqiradi.

- **Chegara:** `docs/adr/ADR-002-core-extraction-boundary.md` + `docs/architecture/core-extraction/`.
- **Qarorlar:** `docs/adr/ADR-003-core-design-decisions.md` (own MetaData · entitlement API-layer · users core-owned).
- **DoD gate'lar:** `assert Base.metadata.tables == IN_TABLES` · `configure_mappers()` · import-purity · alembic round-trip.

Test: `python3 -m pytest core/tests -q` (repo ildizidan).
