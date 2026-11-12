# Tezkino to‘liq audit — 2026-08-02

**Qamrov:** hujjat–kod moslashtirish + xavfsizlik + arxitektura health-check + mahsulot bo‘shliqlari.  
**Repo:** `/home/nsn/Telegram/tezkinobot` · **Usul:** kod va hujjatlarni solishtirish (shu o‘tishda tuzatish yo‘q).  
**Ochiq ishlar uchun asosiy manba:** shu fayl. Yangilangan jonli hujjatlar: `tech-debt-backlog.md`, `security-findings.md`, `module-status.md`.

---

## 1. Qisqa xulosa

Muhandislik voronkasi (reel → bot → Mini App → ticket → play) **qurilgan va testlangan**. Daromad **ixtiyoriy o‘chirilgan**.

**2026-08-02 Fix-now sprinti (8 band) bajarildi:** SEC12 widget→ticket, SEC13 cookie domain, H4-f alembic boot, SEC15/18, SEC4, SEC14, stream-proxy tozalash, hujjat sync.

**2026-08-02 hardening:** SEC3 (login-code IP-bind + lockout), SEC6 (refresh rotate/reuse), H1 faza (a) (core SoT + overlay + backfill). Migratsiya **0019**.

Eng yuqori ochiq ish endi **PO/ops**: narx/free-limit, jonli Stars, §18.5/18.10, deploy; debt: **H1-b** (storage collapse), **H3**, SEC5.

---

## 2. P0 — Hujjat vs kod moslashtirish

| ID | Holat | Dalil |
|---|---|---|
| H1 ikki identity | **TAYYOR (faza a)** | core SoT + AccountProjection; overlay/backfill; **H1-b** FK collapse ochiq |
| H3 mantiq core’da | **OCHIQ** / qolgan extract **PO-BLOKLANGAN** | Katalog→core; File Manager hali platformada |
| H4-f create_all | **TAYYOR** | boot `alembic upgrade head`; escape `TEZKINO_SCHEMA_MODE=create_all` |
| M2 vendored patch.py | **OCHIQ** | `platform/backend/app/patch.py` |
| M3 uch transport | **ESKIRGAN ifoda** → **OCHIQ gibrid** | Haqiqat: **aiogram + pyrotgfork**; Node `src` yo‘q |
| L2 resume partial unique | **OCHIQ** | `library.py` UniqueConstraint nullable `episode_id` bilan |
| AUD-H tv N+1 | **TAYYOR** | `tv.py` bir marta papka olish + xotirada yurish |
| AUD-J core_resume | **TAYYOR** | `routers/me.py` list/upsert resume ishlatadi |
| ADR-018 (a) play-proof | **TAYYOR** | `hmac_sign` + ticket `set_cookie` + play verify; testlar |
| ADR-018 (b) stream-proxy | **TAYYOR** (qoldiq) | `src/` yo‘q; papkada hali `.env` / `data/` / `bot-api-data/` |
| ADR-018 (c) jonli Stars | **OCHIQ** | Adapter bor; daromad yo‘li inert |
| ADR-018 (d) narx modeli | **PO-BLOKLANGAN** | `STARS_DEFAULT_PRICE_XTR=1` placeholder |
| SEC3, SEC6 | **TAYYOR** | IP-bind/lockout + refresh ledger (0019) |
| SEC5, SEC11 | **OCHIQ** | §3 ga qarang |
| SEC1/2/7/9/10 | **TAYYOR** | Hali mustahkam |

---

## 3. P1 — Xavfsizlik og‘irlik matritsasi

### Mustahkam (tasdiqlangan)
SEC1 (JWT prod fail-fast), SEC2 (`ver` yo‘q token revoke), SEC7 (generate-code limit + sweeper), SEC9 (login-code atomik consume), SEC10 (public `telegram_file_id` yo‘q).

### Ochiq / yangi

| ID | Og‘irlik | Bir qator | PO? | Mehnat |
|---|---|---|---|---|
| **SEC12** | **Yuqori** | ✅ Widget `tz_web`/Bearer → ticket | — | ✅ |
| SEC3 | O‘rta | ✅ IP-bind + per-code lockout | — | ✅ |
| SEC4 | O‘rta | ✅ `TRUSTED_PROXY_COUNT` + `client_ip.py` | — | ✅ |
| SEC5 | O‘rta | 7 kunlik access JWT + `?token=` | **Ha** | S |
| SEC6 | O‘rta | ✅ Refresh rotate + reuse detection | — | ✅ |
| **SEC13** | O‘rta | ✅ Play-proof cookie domain validator | — | ✅ |
| **SEC14** | O‘rta | ✅ Widget replay DB store | — | ✅ |
| SEC17 | Past–O‘rta | Forwarded-Host → `playUrl` (base URL bo‘sh bo‘lsa) | Yo‘q | S |
| SEC8 | Past | Qurilma juftlash sessiyasi tabiati (SEC3 yumshatadi) | Yumshoq | M |
| SEC11 | Past | FM public share cinema gate’siz | Ha | M |
| SEC15 | Past | ✅ `LOGIN_WIDGET_MAX_AGE` ≤60 | — | ✅ |
| SEC16 | Past | Prod fail-fast faqat JWT; stream/admin sirlar emas | Yo‘q | S |
| SEC18 | Past | ✅ Production’da localhost CORS yo‘q | — | ✅ |

Ball formulasi: `og‘irlik × ta’sir × ekspluatatsiya / mehnat`  
(og‘irlik: Critical=4, Yuqori=3, O‘rta=2, Past=1).

---

## 4. P2 — Arxitektura health-check

### Chuqurlashtirish imkoniyatlari

1. **Identity faza (b) / H1-b** — Faza (a) tayyor. Keyingi: FK’larni `telegram_id` / bitta jadvalga yig‘ish (breaking ADR).
2. **Sxema yagona manbai (H4-f)** — ✅ boot `alembic upgrade head`.
3. **WatchAccess moduli** — Fayllar: `entitlement.py`, `public_stream.py`, `hmac_sign.py`, cinema `gate.ts`. Muammo: siyosat bilimi tarqoq. Yechim: decide→mint→proof→serve chuqur interfeys.
4. **Env nomlash adapteri** — `DB_URL` vs `CORE_DATABASE_URL`. Yechim: bitta kanonik nom + alias.
5. **Transport tozalash (M2/M3)** — Gibridni saqlash; `stream-proxy` qoldiqlarini olib tashlash; `patch.py` ni izolyatsiya/upstream.
6. **Web admin test yuzasi** — `platform/web/**` da 0 test. Admin gate + CRUD uchun Vitest/Playwright.
7. **Arxitektura xotirasi** — Hujjat/ADR sync: agentlar tugagan ishni qayta “topmasin” (play-proof, AUD-H/J, alembic 0017).

### ADR / hujjat ziddiyatlari (muhim)

| Hujjatda yozilgan | Haqiqat |
|---|---|
| ADR-018 (a)(b) hali blocker | Cookie + Node `src` dekomissiya **TAYYOR** |
| `public_stream.py` “NOT wired” izohi | Jonli `verify_play_proof` |
| ADR-003: platform User DEFINE qilmaydi | `platform.User` hali bor |
| Platform alembic head 0012 | Head = **0017** |
| 883 test | ~655 pytest + cinema vitest |
| M3 uch Telegram transport | Ikki (aiogram + pyrotgfork) |
| ADR-025 `/v1/play` rate-limit | Ataylab cheklanmagan (Range → edge) |

---

## 5. P3 — Mahsulot bo‘shligi

| Yo‘nalish | Klass |
|---|---|
| Katalog / Qidiruv / A1 / Streaming | **Qurilgan** |
| Funnel promo→bot→Mini App | **Qurilgan** |
| CHANNEL gate + join UX | **Qurilgan** |
| Premium / Stars adapterlar | **Qurilgan-inert** (daromad OFF) |
| Payme / Click | **Yo‘q** |
| ADR-018 (a)(b) | **Qurilgan** (hujjatlar eskirgan) |
| ADR-018 (c) jonli Stars xarid | **Qurilgan-inert** / ops |
| ADR-018 (d) narx/free-limit | **PO-qaror** |
| §18.5 film-ochilish UX | **TAYYOR (b)** preview→gate (2026-08-02) |
| §18.10 eksklyuziv oyna | **PO-qaror** |
| §18.6 / ADR-021 analytics | Ichki **Qurilgan**; tashqi SPA `VITE_ANALYTICS_*` bo‘lguncha **inert** |
| §18.8 Referral | **Yo‘q** (TZ-309 TODO) |
| Login Widget ADR-025 | **Qurilgan** (ticket uchun SEC12 to‘liq emas) |
| AsilMedia kontent ingest | **Qurilgan** (ops timer ko‘pincha o‘chiq) |
| Admin CMS | **Qurilgan** (umumiy token) |
| Per-admin RBAC | **Yo‘q** / kechiktirilgan |
| AVOD reklama | **Kechiktirilgan** |
| Deploy mustahkamligi (B2) | **Qisman** (bitta PC origin xavfi) |

---

## 6. Master inventar — prioritetlangan

### Bucket A — Hozir tuzatish (muhandislik) — **2026-08-02 da bajarildi**

| O‘rin | ID | Holat | Nima qilindi |
|---|---|---|---|
| 1 | **SEC12** | **TAYYOR** | `viewer_resolve.py` — `tz_web`/Bearer + initData; `/v1/ticket` ulandi |
| 2 | **Hujjat/ADR sync** | **TAYYOR** | Eski “NOT wired” izoh o‘chirildi; living docs yangilandi |
| 3 | **SEC13** | **TAYYOR** | Prod + `PUBLIC_STREAM_BASE_URL` → `PLAY_PROOF_COOKIE_DOMAIN` majburiy |
| 4 | **H4-f** | **TAYYOR** | Boot = alembic head (`TEZKINO_SCHEMA_MODE=create_all` escape) |
| 5 | **SEC15** + **SEC18** | **TAYYOR** | max_age ≤60 hard-cap; prod’da localhost CORS yo‘q |
| 6 | **stream-proxy qoldiq** | **TAYYOR** | `.env`/data tozalandi; `README.md` dekomissiya belgisi |
| 7 | **SEC4** | **TAYYOR** | `client_ip.py` + `TRUSTED_PROXY_COUNT` / CF-Connecting-IP |
| 8 | **SEC14** | **TAYYOR** | `login_widget_replays` jadval + migratsiya 0018 |

### Bucket B — PO bloklagan

| ID | Kerak |
|---|---|
| ADR-018 (d) / §18.4 | Narx + free-limit raqamlari |
| ADR-018 (c) | Jonli Stars xarid / merchant tayyorligi |
| §18.5 | ✅ Film-ochilish UX (b) preview→gate |
| §18.10 | Eksklyuziv oyna bor/yo‘q + muddat |
| B2 deploy target | Mustahkam host / CD sirlari (yoki “faqat qo‘lda”) |
| B3 / pullik curated ingest | Telegram qatlam uchun manba + litsenziya |
| SEC5 TTL | Access/refresh mahsulot siyosati |
| Payme/Click | Merchant kredensiallari (TZ-308) |

### Bucket C — Keyinroq / debt

H1-b storage collapse · H3 File Manager extract · M2 patch.py · M3 gibrid RFC qayta yozish · L2 resume partial unique · SEC5 TTL · SEC11 FM entitlement · web admin testlar · WatchAccess chuqurlashtirish · PERF-search trigram · referral TZ-309 (provayderlardan keyin).

---

## 7. Keyingi reja (Fix-now + SEC3/6/H1a tugagach)

Fix-now 1–8 + SEC3/SEC6/H1a **yopildi**. Keyingi muhokama uchun (PO / ops):

1. Stars go-live + narx/free-limit (ADR-018 c/d) — hozir OFF
2. Deploy mustahkamligi (B2) + `TRUSTED_PROXY_COUNT=1` prod’da
3. §18.5 / §18.10 mahsulot qarorlari
4. H1-b identity storage collapse (breaking ADR)
5. Payme/Click + referral

---

## 8. Test / infra holati (2026-08-02)

| Yuzasi | Taxminan |
|---|---|
| core pytest | ~54 case / 23 fayl |
| platform backend pytest | ~601+ case (SEC12 testlari qo‘shildi) |
| cinema Vitest | ~45 / 7 fayl |
| web admin | **0** |
| Platform alembic head | **0019_login_widget_replays** |
| Core alembic head | **0004_content_codes** (daraxt bo‘yicha) |

---

## Bog‘liq

- Oldingi audit: `docs/architecture/exhaustive-audit-2026-07-17.md`
- Debt: `docs/process/tech-debt-backlog.md`
- Xavfsizlik: `docs/process/security-findings.md`
- Holat: `docs/architecture/module-status.md`
- Blockerlar (PO): `docs/process/blocker-report.md`
