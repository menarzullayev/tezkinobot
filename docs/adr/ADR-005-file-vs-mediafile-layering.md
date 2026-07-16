# ADR-005: Platform `File` ↔ core `MediaFile` (storage layer), NOT `MediaContent`

**Sana:** 2026-07-17 · **Holat:** Accepted · **Tuzatadi:** ADR-004 drift-audit F2 ("File = MediaContent" — noto'g'ri taxmin edi)

## Kontekst
Sprint 1.9 #2 (WatchProgress → ResumePosition) reconciliation'ida F2 savoli chiqdi: platform `File` core `MediaContent`ga to'g'ri keladimi? Kod o'qilgach (dalil bilan) **taxmin noto'g'ri** ekani aniqlandi:

| | platform `File` (`models.py:83`) | core `MediaContent` |
|---|---|---|
| Rol | Foydalanuvchi **yuklagan** Telegram fayli (Dropbox/Drive kabi) | **Katalog** yozuvi (Netflix kabi) |
| Kalitlar | `file_id`, `file_unique_id`, `folder_id`, `user_id`, `public_hash` | `numeric_id`, `genre`, `release_year`, polimorfik movie/series, FTS |
| Egalik | Per-user, papka ierarxiyasi | Umumiy katalog |

`File` strukturaviy jihatdan core'ning **`MediaFile`**iga (saqlangan Telegram fayli — `telegram_file_id`, `file_size`, `file_type`) mos keladi, `MediaContent`ga emas.

## Qaror
**Domen qatlamlanishi:**
```
MediaContent (katalog: film/serial/anime)
      ↓  1..N
MediaFile  (rendition: 720p/1080p — telegram_file_id)
      ↓
Telegram File (fizik fayl)
```
- **Platform `File` ≈ core `MediaFile`** (storage/rendition qatlami). `MediaContent` EMAS.
- Platform = **storage + streaming + delivery** qatlami; core = **katalog domeni**.
- Katalog (`MediaContent`) platform File'laridan avtomatik HOSIL QILINMAYDI — u alohida (admin/ingest) to'ldiriladi.

## Oqibatlar
- **#2 (WatchProgress → ResumePosition) QAYTA RAMKALANDI:** platform `WatchProgress` = **fayl-resume** (foydalanuvchi o'z faylini davom ettirishi); core `ResumePosition` = **katalog-resume** (kontentni davom ettirish). Ular **DUBLIKAT EMAS** → `WatchProgress` **qoladi**. `core_resume.py` katalog-resume uchun saqlanadi (hozircha ulanmagan — dead emas, **deferred**, katalog delivery qo'shilganda ishlaydi).
- **Sprint 2.0 ("bot → core katalog queries") o'z holicha QO'LLANMAYDI:** platform bot — **Telegram File Manager**, katalog-brauzer emas. Sprint 2.0 qayta ko'lamlanishi kerak (bot katalog-brauzerga aylanadimi — Product Owner qarori bo'lishi mumkin).
- **Reconciliation'ning haqiqiy integratsiyasi:** identity (#1 done) + auth (#3 done). Content/katalog integratsiyasi — alohida, kattaroq mahsulot masalasi.
- **Kelajakdagi tanlov (Product):** agar mahsulot "katalog Telegram-storage ustida" bo'lsa, platform File → core MediaFile mirror qilinadi va katalog qatlami ustiga quriladi. Bu Sprint 2.x RFC'ga chiqadi.

## Status
Accepted. F2 yopildi. Sprint 1.9 shu tuzatilgan asosda hujjatlanadi va yopiladi; Sprint 2.0 qayta ko'lamlanadi.
