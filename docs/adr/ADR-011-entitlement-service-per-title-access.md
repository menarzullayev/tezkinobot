# ADR-011: EntitlementService + per-title access policy (watch-boundary gate)

**Sana:** 2026-07-17 · **Holat:** Accepted

> ADR-003 (`EntitlementService` = API-layer port, `core` payment-agnostic) va ADR-010 (Hybrid model,
> kanal-a'zolik = bepul-tier gate) ni **konkretlashtiradi**. ADR-009 (public katalog read) **saqlanadi** —
> katalog ko'rish ochiq qoladi, gate faqat PLAY (ticket) chegarasida. `/product-council` orqali; PO
> 2026-07-17'da `AskUserQuestion` bilan "per-title access"ni tanladi.

## Kontekst
ADR-010 kanal-a'zolikni bepul-tier gate qildi, lekin gate **qayerda** ishlashi ochiq edi. Hozir
`POST /v1/ticket` (public_stream.py) hech qanday entitlement tekshiruvisiz signed play-URL beradi va
anonim. Kengash uch shaklni ko'rib chiqdi: (A) per-title access + PLAY'da gate, (B) global gate (har play
kanal-a'zolik talab qiladi), (C) seam-only, keyin aktivlashtirish. Tension: **Growth** funnel tepasida eng
past friksiyani (bepul kontent ochiq → A/C), **Finance/Product** enforce qilinadigan gate'ni (A) xohladi.
PO **A**ni tanladi — Hybrid modelning granular, ADR-009'ni buzmaydigan shakli.

## Qaror
**1 — Per-title access policy (platform-side).** Har kontentга access-policy biriktiriladi:
`FREE_PUBLIC · CHANNEL_GATED · PREMIUM · PAY_PER_FILM`. Bu **platform** store'da saqlanadi (ADR-003: `core`
entitlement/payment bilmaydi). **Default = `FREE_PUBLIC`** — klassifikatsiya qilinmagan kontent hozirgidek
anonim o'ynaydi (nol behavior-change; migratsiya-safe).

**2 — `EntitlementService` (API-layer, ADR-003 realized).** `evaluate(context) → Decision`. `context` =
`{content_id, access_policy, viewer: Optional[ViewerIdentity]}`. `Decision` = `allow` yoki
`deny(reason, required_action)` — `required_action ∈ {login, join_channel, premium_required, purchase_required}`.
Access-policy bo'yicha mos gate tanlanadi. Oqim: `POST /v1/ticket → EntitlementService.evaluate → (allow) sign`.

**3 — Gate'lar (pluggable):**
- `FreePublicGate` → doim allow (anonim OK). ADR-009 shu bilan saqlanadi.
- `ChannelMembershipGate` → viewer identity (telegram_id) + konfiguratsiyalangan kanalda a'zolik (`entitlement_channel_id`
  setting) talab qiladi; **davriy** (har `evaluate`da tekshiriladi, ADR-010 §18.3). Viewer yo'q → `deny(login)`;
  a'zo emas → `deny(join_channel)`; kanal konfiguratsiyalanmagan → fail-closed (503/deny). Telegram client orqali
  `get_chat_member`; client uzilgan → deny-closed.
- `PremiumGate` / `PayPerFilmGate` → **stub**: `deny(premium_required)` / `deny(purchase_required)` — §18.4/§18.7
  hal bo'lguncha.

**4 — Viewer identity.** `/v1/ticket` ixtiyoriy viewer identity qabul qiladi (Telegram mini-app `initData`
yoki JWT'dan **oldindan tasdiqlangan** `telegram_id`). `FREE_PUBLIC` uchun viewer shart emas (anonim). Gated
policy'lar uchun viewer majburiy — yo'q bo'lsa `deny(login)`. `initData` tasdiqlash — mini-app/bot ticket
chaqirgan joyda ulanadi (alohida sub-task).

## Oqibatlar
**(+)** Hybrid model granular ishlaydi: bepul kontent frisksiyasiz, faqat gated kontent kanal-a'zolik talab
qiladi; public web cinema saqlanadi (ADR-009). ADR-003 seam'i real. Default `FREE_PUBLIC` → **nol
behavior-change** til klassifikatsiya boshlanguncha. Two-way door: gate list/policy config bilan sozlanadi.

**(+) Ochiladi:** `EntitlementService` + gate-kompozitsiya, `ChannelMembershipGate`, ticket-path wire-in
(default no-op), premium/pay-per-film stub'lari (keyingi §-qarorlarga tayyor seam).

**(−) Ochiq deps (build'ni QISMAN bloklaydi):**
- **Qaysi kanal** (`entitlement_channel_id` — deploy config, §18.3). Yo'q bo'lsa `CHANNEL_GATED` fail-closed;
  `FREE_PUBLIC` ta'sirlanmaydi.
- **Viewer-identity plumbing** (mini-app/bot `initData` → tasdiqlangan `telegram_id`) — gated tomosha uchun.
- **Per-title klassifikatsiya** (qaysi film qaysi policy) — content-lifecycle jarayoni; default FREE_PUBLIC.

**Supersede:** yo'q. ADR-003 seam'ini + ADR-010 gate'ini konkretlashtiradi; ADR-009 saqlanadi (gate PLAY'da,
katalog read emas).
