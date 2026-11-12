# Tezkino platforma — modul holati

**Sana:** 2026-08-02 (rev. 5 — to‘liq audit moslashtirish) · Arxitektura: umumiy `core/` domeni ustida
modulli platforma (ADR-006). Statuslar haqiqiy E2E holatni ko‘rsatadi.
**Master inventar:** [`full-audit-2026-08-02.md`](full-audit-2026-08-02.md).

> **Voronka PIPELINE endi to‘liq ulangan (build + test + boot tekshirilgan):** reel kod → bot (`/promo`,
> `/start`) → `promo.redeem` (attribution) → Mini-App → browse/search → detail → watch (`is_watchable`) →
> `/v1/ticket` (EntitlementService gate + tasdiqlangan `initData` tomoshabin) → `/v1/play` (HMAC Range stream +
> bog‘langan ticketlar uchun play-proof cookie).
> **Jonli tomosha faqat DEPLOY’da tekshiriladi:** Telegram creds + storage-channel’da real kontent
> (File Manager streaming bilan bir xil deploy-shart). Bu “qurilmagan” emas — **deploy/kontent bilan cheklangan**.
> **Web Login Widget (ADR-025):** sessiya mint **Qurilgan**; ticket identity **SEC12 TAYYOR** (initData yoki `tz_web`/Bearer).

| Modul | Holat | Ishlaydi (build/test/boot) | Jonli uchun kerak |
|---|---|---|---|
| **Katalog** | ✅ Qurilgan | browse/filter/sort/search/random/code/detail (public ADR-009) + `is_watchable`/`watch_id` A1 ko‘prik (ADR-012) | — |
| **Qidiruv** | ✅ Qurilgan | substring ILIKE + filter passthrough + relevance ranking, cinema E2E | — |
| **Streaming** | ✅ Qurilgan | `/v1/ticket` (gate + tomoshabin) + `/v1/play` HMAC Range + **play-proof `tz_pp`** (ADR-018 a TAYYOR); katalog A1 | Telegram creds + storage; split-origin uchun `PLAY_PROOF_COOKIE_DOMAIN` |
| **Monetizatsiya/Entitlement** | ✅ Qurilgan (default inert) | per-title gate (FreePublic/ChannelMembership); admin access_policy yozish; tasdiqlangan tomoshabin | §18.4/18.7 (PREMIUM/PAY_PER_FILM stub); kanal config |
| **Promo** | ✅ Qurilgan | domen (attribution, idempotent) + admin CRUD + bot funnel kirish | — |
| **Telegram Bot** | ✅ Qurilgan | file-manager + login-kod/TV + **reel→promo→attribution→Mini-App funnel** | Telegram creds |
| **Cinema §18.5** | ✅ Qurilgan | preview → gate → full (`preview=1` ticket + WatchPlayer) | — |
| **Mini App (Telegram WebApp)** | ✅ Qurilgan | cinema SPA Telegram-aware (`telegram-web-app.js` + `initData` → gate); watch player | Telegram creds + kontent |
| **Web (Cinema)** | ✅ Qurilgan | browse/search/detail/filter + watch player + Login Widget → ticket (SEC12) | kontent; gated web uchun widget yoki Mini App |
| **Web (Kutubxona)** | ✅ Qurilgan | File Manager kutubxonasi + MediaPlayer; **Admin Panel `/admin`** | Telegram creds (streaming) |
| **Admin Panel** | ✅ Qurilgan | `/admin` UI: katalog CRUD + promo CRUD; Vitest + Playwright smoke | per-admin RBAC (kelajak) |
| **File Manager** | ✅ Qurilgan | browse/folder/rename/move/delete/share/progress/stream + router testlar | Telegram creds |
| **Autentifikatsiya** | ✅ Qurilgan | login-kod→bot→verify→JWT; Login Widget → `/v1/ticket` (SEC12) | — |
| **To‘lovlar** | ✅ Qurilgan (daromad OFF) | Stars adapter + grants | **(a)(b) TAYYOR · (c)(d) ochiq** (quyida) |
| **Bildirishnomalar / Retention** | ✅ Qurilgan | mustahkam job queue + self-healing worker; first-watch upsell CTA (ADR-017) | — |
| **i18n (bot)** | ✅ Qurilgan | gettext/`.po` — uz (default) + ru/en/kk, `/language` (ADR-019) | — |
| **API / Workerlar / Kuzatuv** | ✅ Qurilgan | routerlar, `/livez` `/readyz` `/metrics`, login-kod sweeper, root logging, Telegram preflight | metrics scrape stack (deploy) |

## Qolgan gate’lar
1. **Deploy-config / mustahkamlik (B2):** Telegram creds + `STREAM_SIGNING_SECRET`/`ADMIN_TOKEN` + mustahkam host (bitta PC origin xavfi).
2. **Kontent ingest:** storage-channel + A1; AsilMedia **timer yoqilgan** (24h) + bootstrap/keng sync ishga tushirilgan; **PO** manba/litsenziya (B3).
3. **§18 ochiq PO:** ~~18.5 film-ochilish~~ **TAYYOR (b)** · **18.10** eksklyuziv oyna · **18.4** narx/free-limit · Payme/Click creds · referral TZ-309 build.
4. **To‘lovlar go-live (daromad yoqilmagan, ADR-018) — 2026-08-02 moslashtirish:**
   - ~~(a) play-vaqti viewer-proof cookie~~ — **TAYYOR** (kod + test; SEC13 domain xavfi qoladi)
   - ~~(b) legacy Node `stream-proxy` dekomissiyasi~~ — **TAYYOR** (`src/` yo‘q; papka qoldiqlarini tozalash)
   - **(c)** jonli bot + **haqiqiy Stars xarid** — OCHIQ (adapter Qurilgan-inert)
   - **(d)** narx/free-limit modeli — **PO-BLOKLANGAN**
5. **Engineering Fix-now (to‘liq audit 2026-08-02):** SEC12–15, SEC18, SEC4, H4-f, stream-proxy tozalash — **TAYYOR**.

## Infra / reliz
- **CI:** core (ruff/mypy/pytest) · platform (ruff/pytest) · postgres migration+ORM smoke · docker-build+boot ·
  cinema-build · web-build (tsc). **Migratsiyalar:** core + platform alembic. **Boot = alembic head (H4-f)**;
  escape: `TEZKINO_SCHEMA_MODE=create_all`.
- **Testlar (2026-08-02):** ~**655+** pytest + cinema Vitest; web admin Vitest + Playwright smoke (**platform/web**).
- **Platform migratsiya head:** **0020_refresh_sessions_login_lockout**.
- **Prod tip:** `TRUSTED_PROXY_COUNT=1`, `PLAY_PROOF_COOKIE_DOMAIN=.bugvector.uz` (split-origin); `LOGIN_CODE_BIND_IP=true`.

## Xulosa (halol)
**Voronka muhandisligi yashil**; to‘lovlar spine Qurilgan, lekin **daromad OFF**.
**ADR-018 (a)(b), Fix-now, SEC3/SEC6, H1 faza (a) TAYYOR.**
**Haqiqiy ochiq:** Stars/narx (PO), H1-b storage collapse, SEC5 TTL, web-admin testlar.
**PO/ops:** narx, Stars go-live, Payme/Click, §18.5/18.10, deploy mustahkamligi, kontent.
