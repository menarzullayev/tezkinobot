# ADR-022: `/start` onboarding (3 segment) + login-kod phishing teshigini yopish

**Sana:** 2026-07-20 · **Holat:** Accepted · **Manba:** Product Owner qarori (`/product-council`, Security + Architecture linzalari) · **Bog'liq:** ADR-010, ADR-011, ADR-016, ADR-019, ADR-020, ADR-021

## Kontekst

PO `/start` birinchi taassurotini ko'rib chiqishni so'radi ("hozirgi holat juda sodda"). Kengash ikkita
alohida narsani topdi: kutilgan onboarding muammosi **va** kutilmagan jonli zaiflik.

### A. O'lchangan onboarding holati

`start_plain()` (`platform/backend/app/tgbot/funnel.py:134-151`) hammaga bitta statik ekran beradi:

- Matn: *"Bu — shaxsiy media kutubxonangiz. Fayllarni shu yerga yuklang…"* + 3 qadamli fayl-yuklash
  qo'llanmasi + `/myfiles` `/file` `/folders` `/newfolder` buyruqlari.
- Tugmalar: 🌐 Mening kutubxonam (WebApp → `build_web_auth_url` → **library**.bugvector.uz), 📁 Fayllarim, 📂 Jildlarim.
- Kinoteatr **bitta jumlada** eslatiladi, tugmasi yo'q. Kanal-gate umuman tilga olinmaydi.
- Admin uchun **hech qanday tarmoq yo'q** — `/getme` bor, lekin hech qayerda ko'rsatilmaydi.

Bu ADR-020/021 dan keyingi mahsulot bilan ziddiyatda: katalogning 9277 tasi `CHANNEL_GATED` (@tezkinotop),
ommaviy yuza — cinema Mini App, funnel esa reel → kod → bot → **kanalga a'zo** → tomosha. Ya'ni `/start`
funnel'ning yagona majburiy ekrani bo'lgani holda, foydalanuvchini shaxsiy fayl menejeriga yo'naltiradi va
o'sish siklini (ADR-010) kirish nuqtasida uzadi.

### B. Kengash paytida topilgan BLOCKER — device-code phishing

Onboarding tekshiruvi jonli hisob-o'g'irlash vektorini ochdi (mustaqil tasdiqlangan):

1. `/auth/generate-code` **autentifikatsiyasiz** (`platform/backend/app/routers/auth.py:117` — kodning o'z
   izohi: `SEC7: unauthenticated endpoint`), faqat 30/min IP limiti.
2. `/start <CODE>` kodni **hech qanday tasdiqsiz** bog'laydi (`funnel.py:119-122`):
   `login_code.telegram_id = message.from_user.id` → darhol `commit()`.

**Zanjir:** hujumchi ommaviy endpoint'dan kod oladi → qurbonga `t.me/<bot>?start=CODE` yuboradi (oddiy
taklif havolasiga o'xshaydi) → qurbon **bir marta bosadi** → hujumchining brauzer/TV sessiyasi qurbonning
hisobi bilan ochiladi.

### Linzalar

- **Security:** 1 blocker (yuqorida) + 4 major: bot'da **rate-limit middleware yo'q** (promo kod
  enumeratsiyasi), `AUTH_USERS` bo'sh (bot hammaga ochiq), va bot'ga "Tekshirish" tugmasi qo'shilsa u
  ADR-016 cooldown'ini chetlab o'tib umumiy breaker'ni ochishi mumkin. Admin tugmasi shaxsiy chatda
  **xavfsiz** — `BOT_ADMIN_IDS` fail-closed tasdiqlangan (`admin/panel.py:96-97, 522-525`).
- **Architecture:** segmentatsiya `funnel.py` ichida emas — o'sha modul o'z shartnomasida (`funnel.py:6-7`)
  "DB qoidalari bu yerda yashamaydi" deydi. Alohida `onboarding.py` (paket emas, bitta fayl) ADR-006 §4
  inkremental qoidasiga mos. `get_or_create_user` (`bot_common.py:84-144`) hozir yangi/mavjudni
  **ajratmaydi** — ikkala tarmoq ham `return user`. `User.last_active` `/start` da yangilanmaydi, shuning
  uchun uni "qaytgan" signali sifatida ishlatib bo'lmaydi (va bu `metrics.py:74` dagi "24s faol" hisobini
  ham noto'g'ri qiladi — mavjud bug, shu qaror uni fosh qildi). **`start_plain` uchun bironta test yo'q.**
- **Product/Growth:** `/start` — barcha kanallar tugaydigan yagona majburiy ekran; kinoteatr CTA'sining
  yo'qligi funnel'ning eng tepasida sizish.
- **Risk/Legal — yozib qo'yilgan ziddiyat:** Growth balandroq kinoteatr CTA'sini xohlaydi, lekin
  katalogning 9276 tasi provenansi hal qilinmagan crawl (B3). Onboarding'ni kuchaytirish o'sha yechilmagan
  huquqiy yuzani **kattalashtiradi**. Bu o'rtacha qilib yashirilmadi.

## Qaror

### 1. Login-kod: `/login` + tasdiq (ikkala himoya)

- `/start <CODE>` **login kodni claim QILMAYDI** — u faqat promo kod yo'li bo'lib qoladi.
- Kirish faqat **terilgan** `/login <CODE>` orqali (handler allaqachon mavjud: `funnel.py:214`).
- `/login` darhol bog'lamaydi — **tasdiq oynasi** ko'rsatadi, so'ng foydalanuvchi tasdiqlaydi.

**Implikatsiya (PO tanlagan variantning narxi):** `LoginCode` (`models.py`) da qurilma konteksti **yo'q** —
faqat `code`, `telegram_id`, `expires_at`, `created_at`. Kontekstsiz tasdiq — bu *"Tasdiqlaysizmi? [Ha]"*,
ya'ni odamlar o'qimasdan bosadigan oyna, va u tanlangan himoyaning katta qismini bermaydi. Shuning uchun
tasdiq **mazmunli** bo'lishi uchun `login_codes` ga so'rov konteksti qo'shiladi (IP, user-agent'dan
olingan qurilma yorlig'i) + migratsiya, va `/auth/generate-code` uni yozadi.

### 2. Onboarding: uch segment

| Segment | Nima ko'radi |
|---|---|
| **Sovuq** (yangi) | Kinoteatr tanishtiruvi + Mini App tugmasi + kanal-gate konteksti; File Manager ikkilamchi |
| **Qaytgan** | Qisqa salom + davom ettirish yo'li; to'liq qo'llanma takrorlanmaydi |
| **Admin** | Yuqoridagi + admin qatori (`/getme`) — shaxsiy chatda, fail-closed |

Arxitektura: segment→(matn, klaviatura) xaritasi yangi `app/tgbot/onboarding.py` da; segment rezolyutsiyasi
`bot_common.py` da (`get_or_create_user` → `(user, is_new)`, 6 ta call-site yangilanadi). `funnel.py`
faqat aiogram yuzasiga bog'lash bo'lib qoladi.

**Rad etilgan:** A (kinoteatr-birinchi, bitta ekran) — arzonroq, lekin qaytgan foydalanuvchi tajribasi yo'q;
C (minimal patch) — asosiy chalg'ituvchi matn saqlanib qolardi; D (faqat blocker) — funnel kirish nuqtasi
buzuq qolardi.

## Oqibatlar

- (+) Funnel kirish nuqtasi nihoyat mahsulotga mos keladi; kanal-gate konteksti oldindan tushuntiriladi,
  ya'ni foydalanuvchi gate'ga tayyorgarliksiz urilmaydi.
- (+) Phishing zanjiri **uziladi** — bir bosishlik hujum imkonsiz bo'ladi.
- (+) Admin yuzasi nihoyat ko'rinadi (hozir `/getme` faqat bilgan odamga ma'lum).
- (−) Login oqimi **ikki qadam uzayadi** (kod terish + tasdiq). TV'da kod terish allaqachon noqulay — bu
  qabul qilingan narx.
- (−) Schema o'zgarishi: `login_codes` ga kontekst ustunlari + migratsiya.
- (−) `get_or_create_user` imzosi o'zgaradi (6 call-site) — qaytariladigan, lekin shovqinli.
- (−) ~24 yangi i18n yozuvi (4 til × ~6 kalit); `test_i18n_coverage` yetishmagan kalitni hard-FAIL qiladi,
  ya'ni to'rt til bitta commit'da.
- (−) **B3 huquqiy yuzasi kattalashadi** — kinoteatrni balandroq targ'ib qilish hal qilinmagan litsenziya
  masalasini kuchaytiradi. Yozib qo'yildi, hal qilinmadi.

**Oldindan shart:** `start_plain` uchun bazaviy test yo'q — uch tarmoqni qo'shishdan oldin yoziladi.
**Qamrovdan tashqari (alohida ish):** bot rate-limit middleware'i (promo enumeratsiyasi), `AUTH_USERS`
siyosati, `metrics.py:74` "24s faol" hisobining noto'g'riligi.
