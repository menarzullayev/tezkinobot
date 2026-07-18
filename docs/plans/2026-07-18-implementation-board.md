# Tezkino — Implementation Board (JIRA-style)

**Sana boshlandi:** 2026-07-18 · **Manba:** [five-epics-tasklist.md](./2026-07-18-five-epics-implementation-tasklist.md)

**Statuslar:** `📋 TODO` · `🔄 IN PROGRESS` · `👀 REVIEW` · `✅ DONE` · `🚫 BLOCKED`
**Tartib:** Epic 1 → Epic 2 → Epic 5 → Epic 4 → Epic 3

| Epic | Nomi | Status | Progress |
|---|---|---|---|
| EP-1 | Quality selector (Faza 1) | ✅ DONE | 9/9 |
| EP-2 | Server-side state | ✅ DONE | 7/7 |
| EP-5 | Mini-App native | ✅ DONE | 6/6 |
| EP-4 | Notifications | ✅ DONE | 6/6 |
| EP-3 | Payments (credential-free core) | ✅ DONE | SP1+SP2+SP3 (go-live gated) |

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

## EP-2 — Server-side foydalanuvchi holati  🔄 IN PROGRESS

**Cheklov:** server holati tasdiqlangan identity (Mini-App `initData` → `telegram_id`) talab qiladi; anonim brauzer client-side qoladi.

| Ticket | Task | Egasi | Status | Izoh |
|---|---|---|---|---|
| TZ-201 | `ResumePosition.duration_seconds` + core migratsiya 0003 + `core_resume` uzatadi | backend/core | ✅ DONE | + `list_resume` |
| TZ-202 | `core_favorites.py` adapter (list/add/remove) | backend | ✅ DONE | idempotent add |
| TZ-203 | `require_viewer` identity dep (initData→telegram_id, 401) | backend/security | ✅ DONE | faqat imzolangan initData ishonchli |
| TZ-204 | `/api/me` router — favorites + resume (GET/POST/DELETE/PUT) | backend | ✅ DONE | MediaContentRead shape (watch-handle yo'q) |
| TZ-205 | Frontend identity detektsiya (`lib/identity.ts`) | frontend | ✅ DONE | `hasIdentity()`/`authHeaders()` |
| TZ-206 | `favorites.ts`+`resume.ts` serverga sync + `useServerSync` | frontend | ✅ DONE | best-effort mirror + pull/merge; anonim = no-op |
| TZ-207 | Testlar + review | reviewer | ✅ DONE | reviewer: **APPROVED WITH NOTES** (barcha kritik xavfsizlik PASS); N1 (localStorage namespacing) + N2 (SAVEPOINT idempotency) tuzatildi |

## EP-5 — Mini-App native  ✅ DONE

<!--  -->| Ticket | Task | Egasi | Status | Izoh |
|---|---|---|---|---|
| TZ-501 | `telegram.ts` SDK wrapper kengaytirildi (interface + helpers) | frontend | ✅ DONE | hammasi Telegram tashqarisida no-op |
| TZ-502 | Chrome blend (header/bg → `--h-bg`/`--h-panel`) + `themeChanged` | frontend | ✅ DONE | brand saqlanadi, chrome moslashadi |
| TZ-503 | Haptics (play / favorite / share / error) | frontend | ✅ DONE | WatchPlayer + TitleHero |
| TZ-504 | `requestFullscreen` + `closingConfirmation` play'da, exit close'da | frontend | ✅ DONE | immersiv player |
| TZ-505 | Native BackButton immersiv ekranда | frontend | ✅ DONE | DetailView, unmount'da cleanup |
| TZ-506 | Build + brauzer regressiya + review | reviewer | ✅ DONE | reviewer: **APPROVED** (no-op safe, gate o'zgarmagan, lifecycle toza) |

**Keyingi Faza (kelajak):** MainButton (route-boshqaruv), Stars invoice (EP-3 bilan), inline mode + share (bot-side, EP-4), CloudStorage (EP-2 server-sync bilan qoplangan).

## EP-4 — Notifications / retention  🔄 IN PROGRESS

**Delivery:** pyrogram `tg_client.send_message` (jonli bot kerak — lokalda test qilinmaydi). Engine (kim/nima/dedup) to'liq testlanadi.

| Ticket | Task | Egasi | Status | Izoh |
|---|---|---|---|---|
| TZ-401 | Modellar: `NotificationPref` + `TitleFollow` + `NotificationLog` + migratsiya 0009 | backend | ✅ DONE | fresh CREATE, boolean-trap yo'q |
| TZ-402 | `notifications.py` servis — recipients/candidates + compose + deep-link + dedup + send-adapter | backend/telegram | ✅ DONE | send-then-log (offline → retry) |
| TZ-403 | `/api/me/notifications` (prefs) + `/api/me/follows` (POST/DELETE) | backend | ✅ DONE | authed (401 tasdiqlandi) |
| TZ-404 | Admin: `notify/new-content/{id}` + `broadcast` (segment) | backend | ✅ DONE | admin-gated (403 tasdiqlandi), dedup |
| TZ-405 | Testlar (prefs/follows/candidates/dedup/compose) | backend | ✅ DONE | 2 test + 151 platform pass |
| TZ-406 | Review | reviewer | ✅ DONE | reviewer: **APPROVED WITH NOTES** (7/7 fokus PASS, 401/403 live-verified) |

**Follow-up scope:** ✅ per-send rate-limit / FloodWait · ✅ batch-atomik commit · ✅ reminders runnable + admin trigger + cron (`scripts/run_reminders.sh`) · ✅ publish-hook (admin publish → auto notify) — HAMMASI QILINDI (2026-07-18 /goal quick-wins).

## EP-3 — Payments 💰  🔄 IN PROGRESS

**PO qarori (ADR-014, 2026-07-18):** Hybrid model · uchala provayder (Stars+Payme+Click) · referral content-credit.

| Ticket | Task | Egasi | Status | Izoh |
|---|---|---|---|---|
| TZ-301 | `/product-council` gate → ADR-014 + BUSINESS.md | — | ✅ DONE | PO qaror qildi (+ ADR-018 un-defer) |
| TZ-302 | **Viewer-bound ticket** (sign_play + telegram_id, /v1/play re-verify) | streaming/security | ✅ DONE | SP1 `7b0d859` — versioned payload, proxy-source VETO. **Play-time cookie = go-live bloker** |
| TZ-303 | `Transaction` + `EntitlementGrant` modellar + migratsiya 0011 | backend | ✅ DONE | SP2 `95c3f9b` — expires_at nullable, UNIQUE idempotency |
| TZ-304 | Gate wiring: `PayPerFilmGate`/`PremiumGate` grant o'qiydi | backend | ✅ DONE | SP2 — jonli read (`has_active_grant`), fail-closed |
| TZ-305 | Grant logic (`apply_paid_transaction`, idempotent) | backend/payments | ✅ DONE | SP2 — promo.py naqshi (SAVEPOINT), grant-only-webhook |
| TZ-306 | Tests (gate + grant + viewer-bound ticket) + security review | security | ✅ DONE | SP1/SP2/SP3 hammasi security-review PASS |
| TZ-307 | Stars adapter (pre_checkout + successful_payment → grant) | telegram | ✅ DONE (logic) | SP3 `<commit>` — credential-free unit-tested. **Jonli invoice = bot token** |
| TZ-308 | Payme/Click webhook adapterlar | payments/devops | 🚫 gated | merchant credential kerak |
| TZ-309 | Referral content-credit + checkout API + frontend paywall | backend/frontend | 📋 TODO | providerlardan keyin |

**Credential-free core ✅ (SP1/SP2/SP3):** viewer-bound ticket + VETO + grant model/logic/wiring + Stars adapter logic — hammasi kod tayyor, unit-tested, security-review PASS. **Go-live blokerlari (ADR-018):** (1) play-time viewer-proof cookie, (2) Node stream-proxy dekommissiya, (3) jonli bot token + real Stars, (4) narx/free-limit modeli (PO §18.4).

---

## Changelog
- 2026-07-18: Board yaratildi. EP-1 boshlandi.
- 2026-07-18: EP-1 TZ-101..106 (backend) ✅ — stream_variants + migratsiya 0008, ingest, backfill (9,276), ticket/play quality (unsigned selector), DTO available_qualities. E2E tasdiqlandi (480/720/1080 + swap).
- 2026-07-18: EP-1 TZ-107/108 (frontend) ✅ — quality tab [Auto/1080/720/480], localStorage pref, re-ticketsiz URL swap + position-preserve. Screenshot OK. TZ-109 review'da (reviewer agent).
- 2026-07-18: **EP-1 ✅ committed 9d61b7b** (reviewer APPROVED WITH NOTES).
- 2026-07-18: **EP-2 ✅** — core `duration_seconds` + migratsiya 0003, `core_favorites`/`core_resume` adapterlar, `/api/me` authed router (initData), frontend server-mirror + `useServerSync`. Reviewer APPROVED WITH NOTES → N1 (localStorage identity-namespacing) + N2 (SAVEPOINT idempotency) tuzatildi. core+platform+build yashil.
- 2026-07-18: **EP-5 ✅ ca25274 · EP-4 ✅ 33cb83f · EP-3 gate ✅ d001338 (ADR-014).**
- 2026-07-18: **Quick-wins ✅ (/goal)** — Yangi+Top/mashhur rail'lar · view-tracking (ticket→views_count) · release_year sort + noise cleanup · sort UI (Yangi/Mashhur/Reyting) · "Yangi" premiere badge · lazy-load (loading+decoding). Screenshot bilan tasdiqlandi.
- 2026-07-18: **Notif-runtime ✅ (/goal)** — FloodWait+rate-limit+batch-commit (`_deliver`) · `run_reminders` + admin trigger + `run_reminders.sh` cron · publish-hook (admin publish → auto notify, deduped). core+platform (151) + build yashil.
- 2026-07-18: **aiogram HYBRID ✅ (/goal)** — bot yangi arxitektura: **aiogram** (Bot API) = yagona update iste'molchisi (funnel: start/promo/help/web/login/logout_all + File Manager: myfiles/folders/file/upload/rename-FSM) · **pyrotgfork** (MTProto) = `no_updates` chaqiriladigan kutubxona (2GB forward/delete, streaming, entitlement). `bot.py` → `app/bot_common.py` (framework-neutral mantiq) + `app/tgbot/{funnel,filemanager}.py` (aiogram routerlar). getUpdates konflikti yo'q (bir token, bir poller). Spec: `docs/superpowers/specs/2026-07-18-aiogram-hybrid-bot-design.md`. Reviewer CHANGES REQUESTED → private-chat scoping (parity), polling-death observability, dropped-callback spinner tuzatildi. core tegilmagan (ADR-003). platform (151) + ruff yashil. **Jonli test real bot token bilan (keyin).**
- 2026-07-18: **Sibling-project quick-wins ✅ (/goal — 9 QW)** — ~/Telegram 8 loyiha analizidan (ADR-yo'q, docs/plans/2026-07-18-telegram-projects-pattern-transfer.md). Committed:
  · `538c452` resume-on-load + "Davom ettirdik" banner + gate-safe codec fallback (WatchPlayer)
  · `e6efc0c` Telegram startup preflight /readyz (fail-soft, no 503)
  · `47a637d` durable notification-job queue (migration 0010) + self-healing worker backoff
  · `d3e0001` SAVEPOINT-idempotent user upsert + FloodWait-aware pool + retry/circuit-breaker (entitlement fail-CLOSED preserved — security PASS)
  · `c1f65b8` Uzbek i18n catalog (90 keys) + typing indicator + stale-keyboard safety
  Har biri reviewer APPROVED. platform 350 test + cinema 19 vitest + ruff yashil. PO-gated 3 qaror (CHANNEL_GATED UX · first-watch upsell · payments un-defer) → /product-council keyingi.
