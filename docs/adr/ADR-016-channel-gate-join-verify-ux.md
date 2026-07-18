# ADR-016: CHANNEL_GATED join/verify oqimi (dead-end → tugatilgan funnel qadami)

**Sana:** 2026-07-18 · **Holat:** Accepted

## Kontekst

Kanal-a'zolik gate (`ChannelMembershipGate`, `entitlement.py:159`) a'zo bo'lmagan foydalanuvchini
`JOIN_CHANNEL` bilan rad etadi, lekin bu statik dead-end: foydalanuvchiga aniq "qo'shil → tekshir" yo'li
berilmaydi. Funnel aynan shu access qadamida uziladi (BUSINESS.md §2, §18.3).

`/product-council` (2026-07-18) kengashi (Architecture + Security linzalari parallel). Ko'rib chiqilgan
variantlar: **A. live verify tugmali oqim** (PO TANLADI) · B. statik dead-end (hozirgi).

Muhim topilmalar:
- **Architecture:** re-check allaqachon mavjud va jonli — `ChannelMembershipGate` cache-siz, har `/v1/ticket`da
  qayta baholanadi (ADR-011). Mini-App allaqachon `join_channel`ni retry tugmasiga map qiladi
  (`WatchPlayer.tsx:36-54, 343`). Yetishmayotgani: aniq "Kanalga qo'shil" URL tugma + "Tekshirish" relabel +
  kanal URL config. **S effort, Mini-App-first, core'ga tegmaydi.**
- **Security:** fail-closed saqlanadi (resilient_call). LEKIN verify-spam **shared circuit breaker**ni
  (`tg_resilience.py:149`, module-level singleton) ochib global 30s deny qilishi mumkin (self-DoS, MED). "Qo'shil
  → verify → chiq" leak = 1 ticket TTL (900s) — free-tier gate uchun qabul qilinadi (DRM emas).

## Qaror

**CHANNEL_GATED dead-end'ni live-verify tugmali oqimga aylantirish:**
- "📢 Kanalga qo'shil" URL tugma (`entitlement_channel_url` yangi config) + "✅ Tekshirish" tugma (mavjud
  `EntitlementService.evaluate` yo'lini qayta chaqiradi — alohida "yengil" check EMAS, fail-closed saqlanadi).
- **Per-user rate-limit** verify/ticket-recheck yo'lida (min interval 5-10s + cooldown, `get_chat_member`ga
  yetguncha "biroz kuting" javob) — shared breaker'ni bitta spammer'dan himoya qiladi. Client-side debounce ham
  (tugma in-flight'da o'chiriladi).
- Mini-App watch-boundary egalik qiladi; bot funnel-entry'da o'z gate'ini ko'rsatishi mumkin, lekin **server-side
  check bitta** (gate'da, client state'da emas).

## Oqibatlar

**(+)** Dead-end → tugatilgan funnel qadami; free-tier access konversiyasi ↑ (BUSINESS.md §2).
**(+)** Gate qayta ishlatiladi (bitta map entry, ADR-011); core'ga tegmaydi (ADR-003). 1 config + 1 optional
response field, 0 schema. Two-way door.
**(−)** Verify path rate-limit talab qiladi (shared breaker self-DoS) — implementatsiya prerequisite.
**(−)** "Qo'shil→chiq" 1-TTL leak (900s) — free-tier uchun qabul qilingan, bloker emas.
**Veto (Security):** (1) membership cache qo'shilmaydi (fail-closed'ni buzadi). (2) client self-report'ga
ishonilmaydi — yagona ishonchli signal server `get_chat_member`.
**Bog'liq:** ADR-010/011 (channel gate). §18.3 UX qatlamini to'ldiradi.
