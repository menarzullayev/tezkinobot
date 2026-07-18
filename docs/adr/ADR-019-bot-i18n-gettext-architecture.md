# ADR-019: Bot i18n — gettext/.po arxitektura (100+ tilga kengayadigan)

**Sana:** 2026-07-19 · **Holat:** Accepted · **Tur:** Texnik (biznes gate emas — reversible)

## Kontekst

Bot UI matnlari `app/tgbot/i18n.py`da bitta Python dict (`_UZ`, 98 kalit) + `t()` lookup edi — faqat o'zbekcha,
ikkinchi locale uchun seam bilan. PO **100+ tilga kengayadigan** tizim so'radi: hozircha uz (default) + ru + en +
kk; yangi tarjima fayllari oson qo'shilishi; tarjimon-platformalarga mos.

Ko'rib chiqilgan tanlovlar (PO qaror qildi, 2026-07-19):
- **Format:** JSON · **gettext/.po** (PO TANLADI — industriya standarti, plural formalar, tarjimon-tooling) · Python modullar.
- **Til aniqlash:** auto `language_code` · auto+override · **default-uz + settings override** (PO TANLADI).

PO mulohazasi (til aniqlash): birinchi `/start`da til HAR DOIM uz bo'lsin, keyin settings orqali almashtirilsin.
**Auto `language_code` ISHLATILMAYDI** — O'zbekistonda ko'pchilik o'zbekcha gapiradi, lekin Telegram ilovasi
ko'pincha inglizcha, shuning uchun `language_code` noto'g'ri tilni tanlar edi.

## Qaror

**gettext/.po, symbolic dotted-key msgid'lar, per-user settings-override, fayl-per-locale.**

1. **Symbolic-key gettext:** msgid = dotted kalit (`login.code_used`), msgstr = tarjima. Shuning uchun **247
   call-site O'ZGARMAYDI** (`t("login.code_used")` shundoq qoladi). `uz.po` = **reference** (msgstr = o'zbekcha,
   100% to'ldirilgan). ru/en/kk `.po` — **to'liq tarjima qilingan** (2026-07-19); tarjima qilinmagan kalit uz'ga
   EMAS, **slug (kalit nomi) placeholder**ga tushadi (PO 2026-07-19) — tarjima bo'shlig'i ko'rinadigan bo'lsin.
2. **Fayl tuzilishi:** `app/tgbot/locales/<kod>/LC_MESSAGES/bot.po` → Babel/`msgfmt` `.po → .mo`. Supported
   locale'lar papkadan **auto-discover** qilinadi — 100+ tilга kengayadi. Yangi til = `scripts/new_locale.sh <kod>`
   (uz'dan skelet nusxa, tarjimon to'ldiradi).
3. **Til aniqlash:** default **uz** (birinchi kontakt). Auto `language_code` **YO'Q**. Per-user tanlov
   `User.language` (platform DB) da saqlanadi, **`/language` settings** buyrug'i bilan o'zgartiriladi (inline
   tugmalar). aiogram **middleware** har update'da foydalanuvchi locale'ini aniqlaydi → **contextvar** →
   `t()` uni o'qiydi (call-site'lar o'zgarmaydi). Anonim/aniqlanmagan → uz.
4. **Plural:** gettext `ngettext` (har til `Plural-Forms` header'i bilan — uz/ru/kk turli plural qoidalari).
5. **Slug-placeholder (PO 2026-07-19):** tanlangan locale'da tarjima YO'Q kalit → **slug (kalit nomi)** ko'rsatiladi
   (uz fallback EMAS — tarjima bo'shlig'i yashirilmasin, ko'rinsin). uz reference to'liq → hech qachon slug ko'rsatmaydi.
   Genuinely-unknown kalit (hech qaysi catalog'da yo'q) → `KeyError` (dev fail-loud). `add_fallback` OLIB TASHLANDI.
6. **CI:** har locale `.po` reference (uz) kalitlariga nisbatan tarjima qamrovini tekshiradi (yetishmagan/fuzzy
   tarjimalarni ogohlantiradi; slug placeholder tufayli bloklamaydi).

## Oqibatlar

**(+)** 100+ tilga kengayadi (fayl tashlash). Tarjimon-platformalar (Crowdin/Weblate/POEditor) `.po`ni import qiladi.
**(+)** 247 call-site o'zgarmaydi (symbolic key + contextvar). Slug placeholder tufayli tarjima to'liq bo'lmasa ham bot ishlaydi (bo'sh matn emas — kalit ko'rinadi).
**(+)** Plural formalar (gettext). Default uz — birinchi taassurot to'g'ri (auto-detect xatosi yo'q).
**(−)** `.po → .mo` kompilyatsiya qadami (Babel/msgfmt) — build/deploy va test setup'da kerak (loader stale `.mo`ni auto-compile qiladi — dev qulaylik).
**(−)** DB migration: `User.language` (nullable, default 'uz').
**(−)** Symbolic-key .po'da tarjimon dotted kalitni ko'radi — uz.po msgstr reference sifatida ishlatiladi (tool reference-locale ko'rsatadi).
**Supersede:** ADR-yo'q (i18n.py Uzbek-only seam kengaytirildi). Bog'liq: bot i18n (QW#9, `c1f65b8`).
**Kelajak:** frontend (cinema SPA) i18n alohida (React) — bu qaror faqat bot; lekin `.po` format ulashilishi mumkin.
