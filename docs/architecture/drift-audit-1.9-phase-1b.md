# Architecture Drift Audit — Sprint 1.9 phase-1b

**Sana:** 2026-07-16 · Owner qoidasi bo'yicha (har faza oxirida drift audit). **Faqat findings; kod o'zgartirilmadi.**

## Temporary seams (Strangler — retire shartlari bilan)

| Seam | Maqsad | Retire qachon |
|---|---|---|
| `app/core_store.py` | Alohida core engine (mirror store) | Full unification fazasida (bitta DB) |
| `app/core_identity.py` | Identity mirror adapter | Platform identity'ni core'dan O'QIY boshlaganda |
| bot `get_or_create_user` dual-write | Identity'ni core.users'ga mirror | Yuqoridagi bilan birga |
| `app/core_resume.py` | Resume adapter | Pastdagi F2 hal bo'lgach (hozircha **dead**) |

## Findings

### F1 — Dead adapter: `core_resume.py` (MEDIUM)
`core_resume.py` yozildi + tested, lekin **hech qanday live flow'ga ulanmagan** (resume mirror wiring qilinmadi). Sabab — F2. Hozircha o'lik seam. Tavsiya: F2 hal bo'lguncha ushlab turiladi; hal bo'lgach ulanadi yoki qayta ramkalanadi.

### F2 — `WatchProgress` va `ResumePosition` — HAQIQIY dublikat EMAS (RESOLVED → ADR-005)
> **Hal qilindi (2026-07-17, ADR-005):** platform `File` ≈ core `MediaFile` (storage), `MediaContent` emas. `WatchProgress` (fayl-resume) `ResumePosition` (katalog-resume) bilan dublikat EMAS → `WatchProgress` qoladi; `core_resume.py` katalog uchun deferred. #2 shu asosda qayta ramkalandi.

Verified: platform `WatchProgress` **`file_id`** (platform `File` — storage app) bo'yicha keyed; core `ResumePosition` **`mediacontent_id`** (media katalog) bo'yicha. Ular **turli entity**larga resume yozadi:
- `WatchProgress` → foydalanuvchi yuklagan/saqlagan **File**larга (Folder/File storage domeni).
- `ResumePosition` → **katalog kontentiga** (MediaContent — film/serial).

Demak #2 talabi ("WatchProgress'ni ResumePosition foydasiga olib tashla") premisi shubhali: bu ikkisi bir xil narsa emas. Owner aniqlashi kerak: platform `File` = core `MediaContent`mi (unda mapping bor), yoki ular alohida domenlarmi (unda #2 dublikatsiya emas — ikkisi ham qoladi).

### F3 — Duplicated `User` model (LOW — Strangler bo'yicha ataylab)
platform `User`(id PK) + core `User`(telegram_id PK) — ikkalasi mirror orqali mavjud. Migratsiya davomida ataylab; unification fazasida bittaga tushadi. Hozir drift emas, kuzatilyapti.

### F4 — Dual-write consistency (LOW)
Identity ikki joyga yoziladi (platform users + core.users mirror, best-effort). core mirror fail bo'lsa jimgina o'tadi (bot buzilmaydi), lekin core drift qilishi mumkin. Tavsiya: keyingi fazada reconciliation/sync-check job.

## Cleanup candidates (hozir emas)
- Platform identity'ni core'dan o'qishga o'tgach: platform User identity maydonlari + dual-write olib tashlanadi.
- `core_resume.py`: F2 qaroriga qarab ulanadi yoki qayta ramkalanadi.

## Xulosa
phase-1b **#1 (identity mirror)** toza va tested. **#2 (resume)** — F2 domain-mismatch sabab owner qarorini kutadi (seam tayyor, lekin ulanmagan). Drift nazoratda.
