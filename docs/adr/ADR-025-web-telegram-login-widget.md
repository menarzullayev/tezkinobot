# ADR-025: Web identifikatsiya — Telegram Login Widget

**Sana:** 2026-07-28 · **Holat:** Accepted

## Kontekst

`tezkino.bugvector.uz` da filmlar hozir **anonim ko'riladi**. Isbot — autentifikatsiyasiz so'rov:

```
POST /v1/ticket  {"id": "am-5842"}   →  HTTP 200 + imzolangan playUrl
```

Sabab arxitekturaviy emas, ma'lumotda: `AccessPolicy.FREE_PUBLIC` "anonim o'ynaydi" degan default
(`platform/backend/app/entitlement.py:43`), va ingest `access_policy` ni umuman o'rnatmaydi, shuning
uchun deyarli butun katalog shu holatda. Gate qurilgan, lekin qo'llanilmayapti.

PO `channel_gated` ni yangi kontent uchun default qilishga qaror qildi (2026-07-27). Shundan keyin
web `ViewerIdentity` talab qiladi — hozir esa web'da viewer'ni tanish yo'li **yo'q**:
`/v1/ticket` yagona ishonchli manba sifatida Mini App `initData` ni biladi
(`platform/backend/app/routers/public_stream.py:166,180-186`), JWT yo'li ulanmagan.

**Telegram'da OAuth 2.0 yo'q.** `redirect_uri`/`scope`/`refresh_token` yo'q; o'rniga bot token bilan
imzolangan payload beriladi va uni server tekshiradi. Uchta real mexanizm ko'rib chiqildi.

### Ko'rib chiqilgan variantlar

| | Variant | Arxitektura | Security |
|---|---|---|---|
| **A** | Telegram Login Widget saytga qo'shiladi | 5/10 | shartli VETO |
| **B** | Mavjud login-kod oqimi (`routers/auth.py:152,190`) | 3/10 | shartli |
| **C** | Web foydalanuvchi Mini App'ga yo'naltiriladi | 9/10 | qabul qilinadi |

**Kengash tavsiyasi C edi** — nol yangi endpoint/model/migratsiya, va `channel_gated` da A ning
foydasi bitta deny qadamiga qisqaradi (kanalga qo'shilgach qaytish yo'li `chat_member` update orqali
bot DM'iga boradi, brauzer tab'iga emas — `gate_intent.py:11`).

**PO A ni tanladi** (2026-07-28), chunki `tezkino.bugvector.uz` tomosha yuzasi bo'lib qolishi
mahsulot pozitsiyasi uchun muhim. Bu Growth/Product linzalari bilan mos, Security/Architecture/Legal
linzalariga qarshi — ziddiyat haqiqiy va PO uni ko'rgan holda hal qildi.

B rad etildi: ADR-022 aynan login-kod oqimida jonli account-takeover zanjirini topib, oqimni ataylab
sekinlashtirgan; o'sha narxni funnel tepasiga qo'yish teskari savdo.

## Qaror

**Telegram Login Widget** `tezkino.bugvector.uz` ga qo'shiladi, quyidagi **oltita shart majburiy**.
Ular security linzasining shartli vetosini ochadi — shartsiz implementatsiya qilinmaydi:

1. **Alohida verifier.** Widget `secret = SHA256(bot_token)` ishlatadi, Mini App esa
   `HMAC_SHA256("WebAppData", bot_token)`. Ikki **alohida** funksiya; biri o'tmasa ikkinchisini
   sinash (fallback) **qat'iyan taqiqlanadi** — bu klassik forge yo'li.
2. **Alohida qisqa `max_age` ≤ 60 s.** `WEBAPP_INITDATA_MAX_AGE` (hozir 86400) qayta ishlatilmaydi —
   widget payload'i statik, 24 soat = ko'chiriladigan hisob kaliti.
3. **Replay-kesh** — bir martalik nonce yoki `(id, auth_date, hash)` bo'yicha takrorni rad etish.
4. **Callback (JS) rejimi**, redirect emas — payload URL query string'ga tushmasin.
5. Payload **darhol** HttpOnly server sessiyasiga almashtiriladi va URL'dan tozalanadi.
6. BotFather `/setdomain` faqat `tezkino.bugvector.uz` ga. (Narx: bot'ning yagona widget domeni shunga
   sarflanadi — `library.bugvector.uz` boshqa hech qachon widget login ishlata olmaydi.)

**Ketma-ketlik (PO qarori, 2026-07-28):** `channel_gated` default'idan **oldin** play-proof
mexanizmi keladi. Sabab — bugun `/v1/ticket` bergan `playUrl` 900 soniya davomida **har kimda**
ishlaydi va `/v1/play` da rate-limit yo'q (`public_stream.py:333`). Ya'ni gate bugun ulashishni
to'xtatmaydi; u faqat funnel o'lchovini beradi. Tartib:

```
1. play-proof cookie + /v1/play rate-limit
2. Login Widget (6 shart bilan)
3. access_policy = channel_gated default
```

Play-proof cookie ADR-018 da "qiyin" deb belgilangan edi, lekin qayta baholandi: barcha originlar
`*.bugvector.uz` ostida va `PUBLIC_STREAM_BASE_URL` bo'sh (play API bilan bir origin), shuning uchun
`Domain=.bugvector.uz; SameSite=Lax; Secure; HttpOnly` cookie `<video>` subresource so'rovida ham
yuboriladi. Blocker o'ylanganidan yengil.

## Oqibatlar

**(+)** `tezkino.bugvector.uz` tomosha yuzasi bo'lib qoladi — SEO va brauzer orqali kelgan
foydalanuvchi Telegram'ga sakramasdan ko'radi.
**(+)** Web foydalanuvchisi `telegram_id` bilan tanilgach resume/favorites server sinxronizatsiyasi
va analytics viewer bog'lanishi web'da ham ishlaydi.

**(−)** **Ikkinchi credential turi va ikkinchi sessiya hayot-sikli.** `identity.ts:9-11` dagi
`hasIdentity()` boolean credential union'ga aylanadi; ayrilish 1 → ~7 nuqtaga o'sadi
(`api.ts:357`, `useServerSync.ts:13`, `favorites.ts:49`, `resume.ts:34`, `gate.ts:87`,
`me.py:36`, `public_stream.py:180`).
**(−)** Cookie/CORS ishi — kod bazasi buni `public_stream.py:351-360` da ataylab scope'dan
chiqargan edi; endi qaytariladi.
**(−)** Bot'ning yagona `/setdomain` resursi sarflanadi; `*.pages.dev` preview domenlari
autentifikatsiya qilmaydi.
**(−)** Yangi doimiy account-takeover yuzasi (CSRF, session fixation, logout-all propagatsiyasi).
**(−)** `channel_gated` da haqiqiy foyda bitta deny qadami — kanalga qo'shilish qaytish yo'li baribir
bot DM'idan o'tadi. Buni yaxshilash uchun alohida ish kerak.

**Ochiq qoladi (bu ADR hal qilmaydi):**
- `auth.py:147` `X-Forwarded-For` ning eng chap (klient boshqaradigan) elementini oladi — ADR-022
  tasdiq prompt'i shunga tayanadi. `CF-Connecting-IP` ga o'tkazilsin.
- Sessiya modeli: access 7 kun / refresh 90 kun, rotatsiyasiz, qurilma ro'yxatisiz
  (`auth.py:38`, `config.py:76`) — anti-sharing siyosati shu model ustida qurilmaydi.
- `bot_common.py:248-253` 7 kunlik access token'ni URL'ga solib yuboradi.

**Supersedes:** hech nima. **Bog'liq:** ADR-011 (§4 — "initData yoki JWT" seam allaqachon yozilgan),
ADR-016 (channel gate join/verify), ADR-018 (play-proof cookie blocker #1), ADR-022 (login-kod
hardening — B variantini rad etish sababi).
