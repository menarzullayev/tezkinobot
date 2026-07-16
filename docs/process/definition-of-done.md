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

## Sprint 1 core-extraction qo'shimcha gate'lari (ADR-003)

`core/` extraction (Task 1.8) uchun quyidagilar ham majburiy:

- [ ] `assert set(Base.metadata.tables) == IN_TABLES` (9 jadval: `mediacontent`, `movies`, `series`, `cartoons`, `media_files`, `episodes`, `users`, `favorites`, `resume`)
- [ ] `configure_mappers()` import-purity o'tadi (dangling `back_populates` yo'q)
- [ ] Alembic `upgrade → downgrade → upgrade` round-trip o'tadi (enum DROP TYPE'ni qamraydi)
- [ ] FTS funksional GIN indeks + enum DROP TYPE baseline'ga qo'lda yozilgan (autogenerate ularni chiqarmaydi)
- [ ] `core/` `aiogram`/`fastapi` import qilmaydi (ADR-001 import testi)
