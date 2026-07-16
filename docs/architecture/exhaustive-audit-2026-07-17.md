# Exhaustive audit — 2026-07-17 (core + platform, adversarially verified)

**Metod:** 6-lens multi-agent audit (correctness · dialect · async/tx · security · migration · coupling), har topilma
adversarial verifier bilan tekshirilgan. **21 xom → 12 tasdiqlangan** (9 rad etildi, jumladan resume NULL-episode
unique — yozuv yo'li o'lik bo'lgani uchun). Dedup: `get_random` TABLESAMPLE 3 lens topdi → 1 ta.

## ✅ Fixed (bu sessiya — xavfsiz, in-scope)
| ID | Sev | Joy | Muammo | Fix |
|---|---|---|---|---|
| A | **High** | `core/db/session.py` | `get_db_url()` immutable `URL.query`'ni mutatsiya qiladi → `DB_SCHEMA_NAME` o'rnatilsa crash; `str(url)` parolni `***` maskalaydi | `url.set(query=...)` + `render_as_string(hide_password=False)`; `options` bo'shliq bilan. Test + Postgres. |
| B | Med | `core/db/queries/media_queries.py` | `get_random` PG-only TABLESAMPLE guardsiz → SQLite/MySQL crash; fallback erishilmas | dialect-aware (PG TABLESAMPLE+fallback; SQLite/PG `random()`, MySQL `rand()`). Test + PG. |
| E | Low | `core/db/queries/media_queries.py` | rating DESC Postgres NULLS-FIRST → reytingsiz "top"da | `.nulls_last()`. Test + PG. |
| I | Low | `routers/public_stream.py` | admin token `!=` (timing side-channel) | `hmac.compare_digest`. |
| G | Low | `routers/files.py` | WatchProgress get-or-create race → `IntegrityError` 500 | create branch'da `IntegrityError` fallback (reload+update). |

## ⏳ Deferred — Product Owner qarori yoki keyingi ish
| ID | Sev | Joy | Muammo | Nega deferred |
|---|---|---|---|---|
| C | Med | `routers/folders.py:266` | `delete_folder(move_files_to=X)` faqat **to'g'ridan** fayllarni ko'chiradi; ichki papkadagilar CASCADE+SET NULL bilan **root**ga tushadi (X emas) | **Mahsulot xatti-harakati**: to'g'ri semantika (rekursiv reparent) o'zgarishi PO tasdig'ini talab qiladi. Bug, lekin silent data-misplacement (yo'qolmaydi). |
| D | Low | `routers/folders.py:238` | `file_count` `update_folder`da REKURSIV, `list/get`da TO'G'RIDAN — bir papka ikki xil son | **Mahsulot qarori**: `file_count` rekursivmi yoki to'g'ridanmi? Keyin izchil qilinadi. |
| F | Med | `media_queries.py` FTS | Postgres FTS (stemmed whole-word) vs SQLite ILIKE (substring) — bir query, dialektga qarab **turli natija** ('aven' → 'Avengers' SQLite'da topadi, PG'da yo'q) | **Mahsulot qarori**: qidiruv semantikasi (substring/prefix vs full-text). UX ta'siri. `websearch_to_tsquery`/prefix `:*` yoki trigram — dizayn kerak. |
| H | Low | `routers/tv.py:164` | breadcrumb N+1 (har ajdod uchun alohida SELECT) | **Ixtiyoriy perf**: yuqoriga rekursiv CTE bilan bitta so'rovga yig'ish. Past ustuvorlik. |
| J | Med | `app/core_resume.py` | resume seam **o'lik kod**; resume JTBD hali WatchProgress + ResumePosition'da dublikat | **Allaqachon ma'lum** (ADR-005 / drift-audit F1). Catalog moduli qurilganda ulanadi yoki retire. |

## Refuted (adversarial verify — false positive)
- resume NULL-`episode_id` unique konstrainti ineffektiv → **rad**: yagona yozuv yo'li (`upsert_resume`) o'lik (production caller yo'q).
- `media_files` delete-orphan cascade ↔ nullable FK ziddiyati → **rad**: amaliy runtime muammo ko'rsatilmadi.
- resume concurrent upsert MultipleResultsFound → **rad**: write path o'lik.
- + 6 boshqa past-ishonch topilma.

## Xulosa
Core toza (A/B/E fixed + PG-verified). Platforma xavfsizlik/reliability (I/G) qattiqlashtirildi. Ochiq mahsulot-qarorlari
(C/D/F) PO'ga; H/J keyingi ish (Catalog moduli). Barcha fix regression testlar + gate'lar bilan.
