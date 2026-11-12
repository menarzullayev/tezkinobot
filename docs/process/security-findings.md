# Security findings — platform auth path

**Sana:** 2026-07-17 · **Yangilandi:** 2026-08-02 (to‘liq audit) · **Manba:** Sprint 2.0 xavfsizlik review + to‘liq audit P1.
**Qamrov:** JWT, login-kod, auth_version, stream ticket/play, Login Widget (ADR-025), sirlar/CORS.
**Master inventar:** [`docs/architecture/full-audit-2026-08-02.md`](../architecture/full-audit-2026-08-02.md).
**Eslatma:** PO "security" ishini greenlight qilgan (infra). Mahsulot xatti-harakatini o‘zgartiradigan fixlar (masalan
sessiya TTL) PO tasdig‘i talab qiladi.

## Bu sessiya o'zgarishlari — CONFIRMED SAFE ✅
- `datetime.utcnow()` → `time_utils.utcnow()` (naive-UTC): token semantikasi **o'zgarmagan**. python-jose naive `exp`'ni UTC deb oladi (`timegm(exp.utctimetuple())`) — eski yo'l bilan bayt-aynan bir xil. Naive/aware aralashuvi yo'q.
- Login-code muddati `utcnow() + timedelta(minutes=5)`: eski `minute`-arifmetika buzuq edi (minut 55–59'da kod **o'tmishda** tug'ilardi → darhol expire). Yangi forma qat'iy tuzatish — kodni **uzaytirmaydi**.
- `auth_version` global-logout: sog'lom, bypass yo'q (secret'siz).

## Fix-now (xavfsiz, in-scope — SEC1, SEC2) ✅ RESOLVED
| ID | Severity | Joy | Muammo | Fix (bajarildi) |
|---|---|---|---|---|
| SEC1 | **High** | `config.py` | `jwt_secret` default `"change-me-in-production"` — non-empty, "ishlaydi". `JWT_SECRET` o'rnatilmasa xizmat repo-ma'lum sir bilan ko'tariladi → istalgan `telegram_id` uchun token soxtalashtirish (account takeover). | ✅ `environment` sozlamasi + `model_validator`: `ENVIRONMENT=production` va sir bo'sh/placeholder bo'lsa → `ValueError` (fail-fast). Dev/test ta'sirlanmaydi. Test: `test_security_hardening.py`. |
| SEC2 | Low | `auth.py`, `routers/auth.py` | Missing-`ver` bypass: `if token_version is not None and ...` — `ver` claim'siz token revocation tekshiruvini **o'tkazib yuboradi** (logout-all'ga immun). | ✅ `(token_version or 0) < get_auth_version(...)` — ikki joyda (get_current_user + refresh). Test: no-ver token bump'dan keyin 401. |

## Defer — security backlog (dizayn/PO/deploy koordinatsiya kerak)
| ID | Severity | Joy | Muammo | Nega defer |
|---|---|---|---|---|
| SEC3 | Medium | `routers/auth.py` verify-code | verify-code brute-force (claimed kod token beradi) → takeover | ✅ **RESOLVED 2026-08-02**: 8 belgi + IP rate-limit + **consume IP-bind** (`LOGIN_CODE_BIND_IP`, mint/`client_ip_key`) + **per-code lockout** (`failed_attempts` / `locked_until`, migratsiya 0019). Test: `test_login_code_sec3.py`. |
| SEC4 | Medium | `main.py:41`, `routers/auth.py:36` | Rate-limit `get_remote_address` proxy config'ga bog'liq (nginx orqasida bitta bucket, yoki XFF spoofing limitni buzadi) | Deploy/infra (nginx trusted-proxy) koordinatsiya. |
| SEC5 | Medium | `config.py:57`, `auth.py:83` | Access token TTL 7 kun + `?token=` orqali qabul → loglarга sizadi, 7 kun revocationsiz | Sessiya TTL — mahsulot qarori (PO). Streaming uchun JWT o'rniga HMAC ticket — refactor. |
| SEC6 | Medium | `refresh_session.py`, `routers/auth.py` | Refresh token 90 kun, rotation/reuse-detection yo'q → skeleton-key | ✅ **RESOLVED 2026-08-02**: `refresh_sessions` ledger (jti/fid), har refresh rotate qiladi; reuse → family revoke + `auth_version` bump. Pre-SEC6 (jti'siz) refresh rad. Migratsiya 0019. Test: `test_refresh_rotation.py`. |
| SEC7 | Medium | `routers/auth.py:118-145` | `/generate-code` unauth + rate-siz + cleanup yo'q → DB-bloat DoS; kod-kollizyada 500 | ✅ **RESOLVED**: (1) TTL sweeper worker (`app/workers.py`, 5 daq); (2) `@limiter.limit("30/minute")`; (3) IntegrityError → yangi kod bilan retry (503 agar 5 urinishda ham bo'lmasa). Container'da tekshirildi. |
| SEC8 | Low | `bot.py:180-204` | Session-fixation: generated-device va claiming-account bog'lanmagan (device-pairing tabiati) | SEC3 entropy fix bilan yumshaydi. |
| SEC9 | Low | `routers/auth.py:160-194` | Claimed kodda double-consume race (bir vaqtda ikki verify) → ikki token to'plami (bir user) | ✅ **RESOLVED**: atomik consume — `DELETE ... WHERE code=? AND telegram_id IS NOT NULL AND expires_at>=now` + `rowcount==1` g'olib (aks holda "Invalid login code"). Statement-per-atomic SQLite (write-serialize) va Postgres (row-lock) ikkalasida. Klassifikatsiya SELECT'i faqat error-shape + polling semantikasi uchun; mint faqat rowcount==1 dan keyin. Test: `test_login_code_race.py` (6 test). |

## Entitlement review topilmalari (2026-07-17 · `/product-council` funnel fazasi, EntitlementService adversarial review)
| ID | Severity | Joy | Muammo | Holat |
|---|---|---|---|---|
| SEC10 | **High** | `core/schemas/content.py` (`MediaFileRead`/`EpisodeRead`), `routers/catalog.py` | ADR-009 katalog detail'ini public qildi, lekin `MediaContentDetail` xom watch-source `telegram_file_id`ni serializatsiya qilardi → autentifikatsiyasiz `GET /api/catalog/{id}` va `/code/{numeric_id}` stream-handle'ni sizdirardi (schema'ning o'z security-note'iga zid). | ✅ **RESOLVED** (`e1588cf`): `telegram_file_id` public DTO'lardan olib tashlandi (hech bir router/frontend ishlatmasdi; watch server-side ticket orqali resolve qiladi). Test regression-guard'ga aylantirildi; cinema+web mirror'lar sync. ADR-009 saqlanadi. |
| SEC11 | Low | `routers/streaming.py:163` (`GET /api/stream/s/{public_hash}`) | File Manager public share xuddi shu storage-kanaldan (`telegram_storage_channel_id`) entitlement tekshiruvisiz media beradi; ticket sig `(title_id, exp)`ga bog'langan, `channel_message_id`ga emas. **Lekin** exploit hozir yetib bo'lmaydi: `files` va gated `public_titles` da bir xil `channel_message_id`ni yaratadigan oqim yo'q — faqat qo'lda o'zaro-zid misconfig. | 🟡 **LOGGED**: File Manager modulini entitlement gate bilan yarashtirganda ko'rib chiqilsin (ADR-006 modul reconciliation). Hozir real risk yo'q (system oqimlari bilan trigger yo'q). |

## To‘liq audit 2026-08-02 — yangi topilmalar (SEC12+)

| ID | Og‘irlik | Joy | Muammo | Holat |
|---|---|---|---|---|
| SEC12 | **Yuqori** | `viewer_resolve` + `public_stream.create_ticket` | Login Widget `tz_web`/Bearer `/v1/ticket`ga ulanmagan edi. | ✅ **TAYYOR 2026-08-02** — initData yoki JWT (auth_version); test: `test_ticket_web_session.py` |
| SEC13 | O‘rta | `config.py` validator | Split-origin play cookie domain. | ✅ **TAYYOR** — prod + PUBLIC_STREAM_BASE_URL → PLAY_PROOF_COOKIE_DOMAIN majburiy |
| SEC14 | O‘rta | `login_widget_replays` | Replay cache process-local edi. | ✅ **TAYYOR** — DB jadval + migratsiya 0018 |
| SEC15 | Past | `config` + `login_widget._clamp_max_age` | max_age ≤60. | ✅ **TAYYOR** |
| SEC16 | Past | `config.py` prod validator | Fail-fast faqat JWT. | 🔴 **OCHIQ** (keyingi) |
| SEC17 | Past–O‘rta | `public_stream.public_base_url` | Host/XFH → playUrl. | 🔴 **OCHIQ** (keyingi) |
| SEC18 | Past | `main.py` CORS | Localhost prod’da. | ✅ **TAYYOR** — faqat non-production |

**Play-proof cookie (ADR-018 §a):** kodda **TAYYOR**. **SEC4** trusted-proxy: **TAYYOR** (`TRUSTED_PROXY_COUNT`, `client_ip.py`). **H4-f** alembic boot: **TAYYOR**.

## Reja
1. SEC1 + SEC2 + SEC7 + SEC9 + SEC10 + **SEC12–15 + SEC18** — ✅ (2026-08-02).
2. SEC3 + SEC6 — ✅ 2026-08-02. SEC5 = PO TTL (ochiq).
3. SEC11 / SEC16 / SEC17 — keyingi debt.
4. SEC11 — File Manager ↔ entitlement moslashtirish (kelajak).
