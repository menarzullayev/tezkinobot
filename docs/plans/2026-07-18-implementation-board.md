# Tezkino — Implementation Board (JIRA-style)

**Sana boshlandi:** 2026-07-18 · **Manba:** [five-epics-tasklist.md](./2026-07-18-five-epics-implementation-tasklist.md)

**Statuslar:** `📋 TODO` · `🔄 IN PROGRESS` · `👀 REVIEW` · `✅ DONE` · `🚫 BLOCKED`
**Tartib:** Epic 1 → Epic 2 → Epic 5 → Epic 4 → Epic 3

| Epic | Nomi | Status | Progress |
|---|---|---|---|
| EP-1 | Quality selector (Faza 1) | ✅ DONE | 9/9 |
| EP-2 | Server-side state | 🔄 IN PROGRESS | 0/? |
| EP-5 | Mini-App native | 📋 TODO | 0/? |
| EP-4 | Notifications | 📋 TODO | 0/? |
| EP-3 | Payments (💰 gate) | 📋 TODO | 0/? |

---

## EP-1 — Adaptiv sifat tanlash (Faza 1: mavjud 480/720/1080)  🔄 IN PROGRESS

| Ticket | Task | Egasi | Status | Izoh |
|---|---|---|---|---|
| TZ-101 | `PublicTitle.stream_variants` (JSON) ustuni + migratsiya 0008 | backend/streaming | ✅ DONE | Text nullable |
| TZ-102 | Ingest barcha http sifatlarni `stream_variants`ga yozadi | streaming | ✅ DONE | `all_streams()` helper |
| TZ-103 | Mavjud 9,276 `PublicTitle` backfill (genrelarga tegmasdan) | backend | ✅ DONE | 9,276 (7,805 multi-quality) |
| TZ-104 | `POST /v1/ticket` `quality` param → playUrl | streaming/security | ✅ DONE | UNSIGNED selector (HMAC o'zgarmadi — xavfsiz) |
| TZ-105 | `GET /v1/play` variant tanlash + past-sifat fallback | streaming | ✅ DONE | exact→nearest→best→legacy |
| TZ-106 | `/api/catalog/{id}` DTO `available_qualities` | backend | ✅ DONE | labellar, watch-handle emas |
| TZ-107 | `WatchPlayer` sifat menyusi + data-saver | frontend | ✅ DONE | [Auto/1080/720/480] tab, screenshot OK |
| TZ-108 | Sifat pref saqlash (localStorage) + URL swap (re-ticketsiz) | frontend | ✅ DONE | `lib/quality.ts`, position-preserve |
| TZ-109 | Testlar + review | reviewer | ✅ DONE | 10 unit + 147 platform pass; reviewer: **APPROVED WITH NOTES** (3 security vektor yopiq) |

---

## EP-2 — Server-side foydalanuvchi holati  📋 TODO
_(tickets Epic 1 tugagach ochiladi)_

## EP-5 — Mini-App native  📋 TODO
_(tickets keyinroq)_

## EP-4 — Notifications  📋 TODO
_(tickets keyinroq)_

## EP-3 — Payments 💰  📋 BLOCKED (needs /product-council)
_(tickets ADR'dan keyin)_

---

## Changelog
- 2026-07-18: Board yaratildi. EP-1 boshlandi.
- 2026-07-18: EP-1 TZ-101..106 (backend) ✅ — stream_variants + migratsiya 0008, ingest, backfill (9,276), ticket/play quality (unsigned selector), DTO available_qualities. E2E tasdiqlandi (480/720/1080 + swap).
- 2026-07-18: EP-1 TZ-107/108 (frontend) ✅ — quality tab [Auto/1080/720/480], localStorage pref, re-ticketsiz URL swap + position-preserve. Screenshot OK. TZ-109 review'da (reviewer agent).
