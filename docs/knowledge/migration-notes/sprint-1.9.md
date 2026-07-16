# Migration Notes — Sprint 1.9 (Platform Reconciliation)

**Sana:** 2026-07-16 … 2026-07-17 · **Holat:** CLOSED (tuzatilgan asosda) · **ADR:** ADR-004 (strategiya), ADR-005 (F2 tuzatish)

## Maqsad
Transport-mustaqil `core/` ni `platform/backend`ga **buzmasdan** (non-breaking, reversible, regression-tested) integratsiya qilish (Strangler Pattern).

## Bajarildi ✅
| Ish | Natija |
|---|---|
| Platform WIP baseline | Commit qilingan toza baseline (formatting + bot features, owner WIP) |
| **#3** auth_version → auth/session domeni | `app/auth_session.py`; `User`dan ko'chirildi; 6 call-site rewired; **2 regression test** (token-revocation identical); main'ga merged |
| **core DB-agnostic** | FTS GIN indeks Postgres-only (`ddl_if`); core sxemasi SQLite/MySQL/Postgres'da `create_all` bo'ladi; test |
| **#1** identity seam + mirror | `app/core_identity.py` (get/upsert core.users); bot `get_or_create_user` core.users'ga mirror qiladi (best-effort, non-breaking); `app/core_store.py` alohida core engine (dialect-flexible); **4 test** |

## Qayta ramkalandi (ADR-005) 🔁
**#2 (WatchProgress → ResumePosition)** — bajarilmadi, chunki **premisa noto'g'ri edi**. Kod tahlili (drift-audit F2): platform `File` ≈ core `MediaFile` (storage), `MediaContent` emas. Demak:
- `WatchProgress` = **fayl-resume** (shaxsiy storage) · `ResumePosition` = **katalog-resume** (Netflix-domeni). **Dublikat emas.**
- `WatchProgress` **qoladi**; `core_resume.py` seam katalog-resume uchun **deferred** (dead emas).

## Deferred / keyingi
- **Full storage unification** (bitta DB, platform.users→core.users) — buzuvchi faza, alohida ADR.
- **Sprint 2.0 qayta ko'lamlash** — platform bot Telegram File Manager; "bot → katalog queries" o'z holicha qo'llanmaydi (Product Owner: bot katalog-brauzerga aylanadimi?).
- **DB-agnostic follow-ups** — alembic migratsiya dialect-aware, search query dialect-explicit.

## Quality gates (Sprint 1.9)
- core: **26 pytest** · platform: **8 pytest** · ruff clean · mypy clean.
- Har commit reversible (`git revert`); main tree toza; owner WIP baseline'da saqlangan.

## Commit'lar (feature/core-boundary-analysis)
`chore(platform) WIP baseline` → `feat(platform) #3 auth_session` → `merge #3` → `feat(core) DB-agnostic` → `feat(platform) #1 identity seam` → `feat(platform) #2 resume seam` → `feat(platform) #1 phase-1b mirror` → `docs drift-audit` → `docs(adr) ADR-005` → `docs migration-notes`.

## Lessons learned
Owner qarori ("File=MediaContent") va dastlabki taxmin **kodni o'qib** rad etildi (ADR-005). Migratsiyada premisani kod bilan tekshirish — noto'g'ri, qimmat mapping'ni oldini oldi. Har faza oxirida **drift-audit** shu topilmani yuzaga chiqardi.
