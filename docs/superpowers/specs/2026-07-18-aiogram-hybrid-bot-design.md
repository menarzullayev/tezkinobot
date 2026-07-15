# Tezkino Bot — aiogram + pyrotgfork Hybrid (design)

**Sana:** 2026-07-18 · **Holat:** Approved (PO) · **Egasi:** telegram · **Bog'liq:** ADR-003 (core payment-agnostic), ADR-006 (platform arxitektura)

## Kontekst / Muammo

Hozirgi bot **pyrotgfork** (MTProto, `pyrogram` fork) ustida qurilgan — barcha buyruq/callback handlerlar
`@tg_client.on_message` orqali. PO zamonaviy bot funksiyalari (Telegram Stars invoice, Mini-App, inline,
yangi Bot API layer'lar) uchun **aiogram** (Bot API framework) qo'shishni so'radi.

Texnik cheklov: **bitta bot tokeni faqat BITTA `getUpdates` iste'molchisiga ruxsat beradi** (Telegram Bot API
qoidasi — ikki poller = `Conflict: terminated by other getUpdates`). API *chaqiruvlari* (send/forward/delete/
download) bu cheklovga tushmaydi. Shu bilan birga aiogram (Bot API) 20MB fayl chegarasiga ega — bizga katta
fayllar (2GB gacha) uchun MTProto (pyrotgfork) kerak.

## Qaror — Hybrid, aiogram = yagona update eshigi

- **aiogram** — barcha update'larni oladi (`Dispatcher.start_polling`): funnel buyruqlari + File Manager
  buyruq/callback'lari + fayl-yuklash.
- **pyrotgfork** — `no_updates=True` (BARCHA client). Update olmaydi; faqat **chaqiriladigan MTProto kutubxona**
  bo'lib qoladi: katta fayl forward/delete, streaming (Range/download), entitlement `get_chat_member`.

Bu — hujjatlashtirilgan standart hybrid naqsh (aiogram = buyruq layer, pyrogram = katta fayl / userbot).

### Coexistence mexanizmi (asosiy nuqta)

`platform/backend/app/telegram.py`da client pool `no_updates=(i > 0)` → **`no_updates=True`** (barcha, main ham).
Shundan keyin pyrotgfork hech qanday update iste'mol qilmaydi; aiogram yagona iste'molchi bo'ladi → `getUpdates`
konflikti yo'q. Ikkala kanal (aiogram Bot API poll + pyrotgfork MTProto call) bir tokenda birga yashaydi.

## Me'moriy holat (go-forward)

```
aiogram  (YAGONA update eshigi — Dispatcher.start_polling background task)
├─ Funnel:        /start (login-code + promo deep-link)  /promo  /help  /web  /login  /logout_all
├─ Auth middleware: check_auth (auth_users allow-list, /start uchun polite reject)
├─ File Manager:  /myfiles /folders /newfolder /file /deletefolder  + folder/file callback UI
│                 · fayl-yuklash → pyrotgfork.forward_to_storage_channel() [MTProto call]
│                 · rename/newfolder → aiogram FSM (StatesGroup, 60s timeout ekvivalenti)
│                 · delete → pyrotgfork.delete_from_storage_channel() [MTProto call]
└─ Funnel callbacks: logout_all confirm/cancel, get_web_link

pyrotgfork  (no_updates=True — chaqiriladigan MTProto kutubxona)
├─ forward_to_storage_channel / delete_from_storage_channel  (2GB gacha)
├─ streaming: get_message_from_channel, download, Range serving
└─ entitlement: get_chat_member (ADR-011)

core/ + promo + entitlement + DB  →  O'ZGARMAYDI (ADR-003: core payment/framework-agnostic)
```

## Komponentlar

### 1. `app/bot_common.py` (yangi — framework-neutral shared layer)
`bot.py`dan biznes-yordamchilar bu yerga ko'chadi, ikkala framework ham import qiladi (duplikatsiya yo'q,
circular import yo'q):
- `get_or_create_user(telegram_id, username, first_name, last_name)` — platform User + core mirror
- `mint_web_login_token(db, telegram_id)` — auth_version-aware web/mini-app token
- `dispatch_promo_code_result(code, user_id) → PromoResult` — **sof mantiq** (promo_redeem chaqiradi, javob
  matnini QAYTARADI, Telegram surface'ga bog'liq emas). aiogram/pyrogram bu natijani o'z tugma'lariga o'raydi.
- `format_size`, `format_duration`, `sanitize_filename` — sof yordamchilar

### 2. `app/tgbot/__init__.py` (yangi — aiogram factory)
- `build_bot() → Bot | None` — token bo'lsa `Bot(token, default=DefaultBotProperties(parse_mode=MARKDOWN))`,
  bo'lmasa `None` (graceful, `_DisconnectedClient` ruhida).
- `build_dispatcher() → Dispatcher` — Router'larni ulaydi.

### 3. `app/tgbot/funnel.py` (yangi — aiogram Router)
Funnel handlerlar: start/promo/help/web/login/logout_all + check_auth middleware (aiogram `outer_middleware`)
+ funnel callbacklar. `bot_common` yordamchilarini qayta ishlatadi. Telegram surface aiogram
(`Message`, `InlineKeyboardBuilder`, `WebAppInfo`, `CallbackQuery`) — biznes-mantiq ko'chmaydi.

### 4. `app/tgbot/filemanager.py` (yangi — aiogram Router)
File Manager handlerlar: /myfiles /folders /newfolder /file /deletefolder + fayl-yuklash + folder/file callback
UI. Fayl-yuklash: aiogram update oladi → `forward_to_storage_channel(message)` (pyrotgfork MTProto) → DB.
rename/newfolder interaktiv oqim: pyrogram `wait_for_message` → aiogram **FSM** (`StatesGroup` + `FSMContext`).

### 5. `app/telegram.py` (o'zgartirish)
- `no_updates=(i > 0)` → `no_updates=True` (barcha client). Izoh yangilanadi.
- `_DisconnectedClient` saqlanadi (kredensial yo'q holat). `on_message`/`on_callback_query` stublar olib
  tashlanishi mumkin (endi hech kim chaqirmaydi), lekin xavfsizlik uchun qoldirsa ham zarar yo'q — MTProto
  call stublar (`get_messages`/`delete_messages`/`get_chat_member`) SAQLANADI.
- `forward_to_storage_channel` endi aiogram `Message` emas, pyrotgfork orqali ishlaydi. **Diqqat:** aiogram
  `Message` obyekti pyrotgfork `message.copy()` bilan mos emas. Yechim: fayl-yuklash handleri aiogram
  message'dan `chat_id`+`message_id` oladi, keyin pyrotgfork `tg_client.copy_message(storage, from_chat, msg_id)`
  yoki `get_messages` → `copy` bilan forward qiladi (MTProto). `forward_to_storage_channel` signaturi shunga
  moslashtiriladi (aiogram message qabul qilmaydi — id'lar qabul qiladi).

### 6. `app/main.py` (o'zgartirish)
- `from . import bot  # noqa` OLIB TASHLANADI.
- lifespan: pyrotgfork pool start (`start_all_clients`, hammasi no_updates) + agar token bo'lsa aiogram
  `Bot`/`Dispatcher` quriladi va `asyncio.create_task(dp.start_polling(bot))` background task sifatida.
- shutdown: aiogram task cancel + await + `bot.session.close()`, keyin `stop_all_clients()`.

### 7. `bot.py` (retire)
Funnel + File Manager handlerlari aiogram'ga ko'chgach, `bot.py` bo'sh qoladi → o'chiriladi (yoki faqat
tarixiy izoh qoldiriladi). Barcha `on_message`/`on_callback_query` registratsiyalari yo'qoladi.

### 8. `requirements.txt`
`aiogram>=3.28` qo'shiladi (3.28.2 allaqachon o'rnatilgan).

## Fayl-yuklash oqimi (PO tasdiqlagan)

```
user → katta fayl → aiogram update (Message: video/audio/document, file metadata + chat_id/message_id)
     → forward_to_storage_channel(from_chat_id, message_id)   [pyrotgfork MTProto copy → storage channel]
     → File(...) DB'ga saqlash (channel_message_id = forwarded.id)
     → aiogram reply: "✅ File saved" + manage tugmalar
```

Katta fayl (2GB) MTProto orqali forward bo'ladi — aiogram Bot API 20MB chegarasi chetlab o'tiladi.

## Xavfsizlik / mantiq kafolatlari

- **Biznes-mantiq ko'chmaydi** — core/promo/entitlement/DB o'zgarmaydi (ADR-003). Faqat Telegram surface.
- `mint_web_login_token` auth_version claim'ini saqlaydi (SEC2 — logout-all token'larni bekor qiladi).
- `/login` kodi `secrets` bilan (SEC3 — 8-char keyspace) — o'zgarmaydi.
- check_auth allow-list mantig'i saqlanadi (aiogram outer middleware sifatida).
- Bot hozir jonli emas (real token yo'q) → hech qanday ishlaydigan foydalanuvchi buzilmaydi; migratsiya uchun
  xavfsiz payt.

## Test / DoD

- Import/load: `python3 -c "import app.main"` xatosiz.
- `ruff check platform/backend/app` toza.
- `python3 -m pytest platform/backend/tests -q` — 151 test yashil (bot layer testlari yo'q; notif engine
  `send_to` patch bilan test qilinadi, o'zgarmaydi).
- Frontend build tegilmaydi.
- Mustaqil reviewer agent → APPROVED.
- **Jonli bot testi DEFERRED** — real bot token `.env`da bo'lganda (PO beradi). Bu passda faqat struktura +
  yuklanish + review.

## Reversibility

**Two-way door.** aiogram layer additiv; kerak bo'lsa `bot.py`ni git'dan qaytarish + `no_updates=(i>0)` tiklash
bilan pyrotgfork-only holatga qaytish mumkin. core tegilmagani uchun ma'lumot migratsiyasi yo'q.
