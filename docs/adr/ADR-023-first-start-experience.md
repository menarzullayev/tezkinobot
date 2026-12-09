# ADR-023 — Ilk `/start` tajribasi: 20 ta PO qarori

**Sana:** 2026-07-20 · **Holat:** Accepted · **Qaror qabul qildi:** Product Owner (interaktiv sessiya)

## Kontekst

ADR-022 `/start` uchun uch segmentli onboarding joriy qilgan edi (sovuq / qaytgan / admin). Undan keyin
ikkita yangi dalil bazasi paydo bo'ldi:

1. **Chuqur qidiruv** (103 agent, 25 ta adversarial tekshiruvdan o'tgan topilma) — hind/malayalam auto-filter
   ekosistemasining funnel, gate va monetizatsiya naqshlari. O'zbek bozori bo'yicha **nol dalil** topgan.
2. **Jonli kuzatuv** ([`docs/research/competitor-bots/`](../research/competitor-bots/README.md)) — 10 ta
   o'zbek kino-botiga `/start` yuborilib, xom javoblar yozib olindi. Yuqoridagi bo'shliqni yopdi.

Bu ADR ilk `/start` bo'yicha 20 ta qarorni qayd etadi. Har biri PO tomonidan `AskUserQuestion` orqali
tanlangan; CTO tavsiyasi har variant yonida berilgan. **17 tasida tavsiya qabul qilindi, 3 tasida PO
boshqacha yo'l tanladi** — ular quyida alohida belgilangan.

## Qaror

### A. Birinchi ekranning vazifasi

| # | Qaror | Tanlov |
|---|---|---|
| 1 | Ekranning asosiy vazifasi | **Darhol tomoshaga yo'naltirish** — kinoteatr birlamchi, matn minimal |
| 2 | Gate qachon ishlaydi | **PLAY chegarasida** (ADR-011 saqlanadi), `/start`da emas |
| 3 | Katalog gate'siz ko'rinadimi | **Ha** — ko'rish erkin, faqat tomosha yopiq |
| 4 | Til | **Doim o'zbekcha** (default), settingsdan o'zgartiriladi ⚠️ *PO tavsiyadan chetlashdi* |

**#4 izohi:** CTO tavsiyasi Telegram `language_code`dan avtomatik aniqlash edi. PO auditoriyaning
ko'pchiligi o'zbek ekanini asos qilib, qat'iy uz defaultni tanladi. uz/ru/en/kk katalogi saqlanadi va
sozlamalar orqali ochiq qoladi.

### B. Gate mexanikasi

| # | Qaror | Tanlov |
|---|---|---|
| 5 | Majburiy kanallar soni | **Cheklanmagan, sozlanadigan — DAROMAD MANBAI** ⚠️ *PO tavsiyadan chetlashdi* |
| 6 | A'zolik tekshiruvi | **Avtomatik (`chat_member` update) + tugma zaxira** |
| 7 | Gate o'tilgach qayerga | **So'ralgan filmga — holat `callback_data`da saqlanadi** |
| 8 | A'zolik turi | **Haqiqiy a'zolik** (join-request emas) |
| 10 | Bir vaqtda ko'rsatiladigan slot | **Maksimum 3 ta, navbat bilan aylanadi** |

**#5 izohi:** CTO tavsiyasi bitta kanal (`@tezkinotop`) edi. PO gate'ni **reklama inventari** sifatida
ishlatishni tanladi: kanal/guruh va biznes egalari Tezkino orqali o'z auditoriyasini o'stiradi. Bu
Tezkino'ning biznes modelini kengaytiradi va uchta yangi talab tug'diradi (§Oqibatlar).

### C. Kirish nuqtasi va shaxs

| # | Qaror | Tanlov |
|---|---|---|
| 9 | Reelda nima chop etiladi | **Ikkalasi** — bosiladigan `?start=KOD` havola + ko'rinadigan kod |
| 11 | Ism bilan murojaat | **Ha** |
| 12 | Telefon raqami | **Hech qachon so'ralmaydi** |

### D. Navigatsiya va kontent

| # | Qaror | Tanlov |
|---|---|---|
| 13 | Asosiy CTA | **🎬 Kinoteatr (Mini App)** |
| 14 | Klaviatura | **Ikkalasi** — inline (kontekstli) + doimiy ReplyKeyboard (navigatsiya) |
| 15 | Qidiruv | **Matn yozilsa darhol + inline query** (`@tezkinotopbot ...` istalgan chatda) |
| 16 | Buyurtma (yo'q filmni so'rash) | **Ha** — talab signali sifatida |

### E. Pul va ushlab qolish

| # | Qaror | Tanlov |
|---|---|---|
| 17 | Premium birinchi ekranda | **Ha — gate ekranida "yoki PREMIUM"** ⚠️ *PO tavsiyadan chetlashdi* |
| 18 | Bepul kvota | **1 ta film bepul, keyin gate** |
| 19 | Yangi filmlar xabari | **Kanal orqali** — a'zolikning o'zi yetadi |
| 20 | Ijtimoiy isbot | **Katalog hajmi + foydalanuvchi/ko'rishlar soni — REAL raqamlar** |

**#17 izohi:** CTO tavsiyasi premiumni keyinroq (gate'ga 2-3 marta urilgach) ko'rsatish edi, chunki
premium gate'ni chetlab o'tsa — #5 bo'yicha sotilayotgan inventar kamayadi. PO raqobatchilarning
isbotlangan naqshini tanladi (@Maxfiy_kinobot 127k, @kinogold_tv, @UZPLAY_TV — hammasi shunday qiladi).
Kannibalizatsiya xavfi Oqibatlarda qayd etilgan.

## Oqibatlar

### (+)

- Funnel'ning har bosqichi endi aniq qaror bilan qoplangan — "shunchaki shunday qilingan" joy qolmadi.
- Gate qayta urinishi holatni saqlaydi — chuqur qidiruv butun ekosistemadagi yagona chindan yaxshi UX
  ixtiro deb topgan naqsh (#7).
- Avtomatik a'zolik tekshiruvi (#6) kuzatilgan 10 raqobatchining **hech birida yo'q** — farqlovchi.
- Mini App birlamchi CTA (#13) — raqobatchilar takrorlay olmaydigan yagona ustunlik.
- Inline query (#15) yangi viral kanal ochadi: foydalanuvchi istalgan chatda film topib do'stiga yuboradi.

### (−) va yangi talablar

1. **Gate = inventar (#5) uchta narsani talab qiladi:** slot boshqaruvi admin paneli (qo'shish/o'chirish,
   muddat, holat), har kanal bo'yicha qo'shilish hisobi (mijozga hisobot), va rotatsiya mantig'i (#10).
   Bularsiz slotni sotib bo'lmaydi.
2. **Kannibalizatsiya (#17 × #5):** premium gate'ni chetlab o'tadi, ya'ni premium foydalanuvchi hamkor
   kanalga qo'shilmaydi. Tavsiya etilgan yumshatish: hamkorlarga **haqiqiy qo'shilish bo'yicha** (CPA)
   hisob-kitob qilish — premium foydalanuvchi hisobga kirmaydi, shunda manfaatlar mos keladi va hech kim
   aldanmaydi. Fiksirlangan oylik narx bo'lsa, premium ulushi o'sgani sari hamkor yutqazadi.
3. **Real raqamlar (#20) oldindan tuzatishni talab qiladi:** hozir `metrics.py`dagi "24 soatlik faol"
   ko'rsatkichi noto'g'ri, chunki `/start` `User.last_active`ga yozmaydi. Ekranda real raqam ko'rsatishdan
   OLDIN shu tuzatilishi shart — aks holda ko'rsatkich yolg'on bo'ladi.
4. **Bepul kvota (#18)** bepul ko'rishlarni hisoblash mantig'ini talab qiladi (per-user, core'da emas —
   entitlement API qatlamida, ADR-003 bo'yicha).
5. **#4 (qat'iy uz)** ru/kk auditoriyasi uchun birinchi taassurotni yomonlashtirishi mumkin. Sozlamalar
   yo'li ochiq va ko'rinadigan bo'lishi kerak.

## Implementatsiya holati (2026-07-20)

Yigirmasi ham kodda. Commitlar: `409b9a0` (#20 sharti — `last_active`), `73dd609` (#6/#7), `efcf649`
(#9/#15/#16), `14f8da2` (#1/#11/#13/#14/#20), `5092469` (#5/#10), `aba2483` (review tuzatishlari).

**Bajarildi:** #1 #2 #3 #4 #6 #7 #9 #10 #11 #12 #13 #14 #15 #16 #18(qisman) #19 #20.
#4 kod o'zgarishisiz bajarilgan edi — `resolve_user_locale` allaqachon doim `uz` qaytaradi.

**Qolgan ish:**

1. ~~Slot sotish uchun admin paneli (#5)~~ ✅ **BAJARILDI** — `/getme → 🧩 Gate slotlari`. Kanal forward
   qilinadi yoki @username yuboriladi; panel botning o'sha kanalda **admin ekanini tekshiradi** va admin
   bo'lmasa slot yaratmaydi (usiz Telegram qo'shilish haqida xabar bermaydi — hamkor nol oladi va buni hech
   kim sezmaydi). Taklif havolasi o'zimiz tomonidan yaratiladi. Hisoblangan slotni o'chirib bo'lmaydi —
   faqat faolsizlantirish (`joins_count` va `gate_slot_joins` — bu schyot).
2. **CPA hisob-kitobi (#5 × #17).** Kod endi har hamkor uchun *unikal* qo'shilishni sanaydi — ya'ni schyot
   uchun to'g'ri raqam bor. Hamkor bilan shartnomani shu raqamga bog'lash — biznes jarayoni, kod emas.
3. **#18 bepul kvota** — qaror qabul qilingan, entitlement qatlamida hisob mantig'i hali yozilmagan.
4. **#20 tomoshabin soni** 500 chegarasidan past bo'lgani uchun hozir ko'rsatilmaydi (katalog hajmi
   ko'rsatiladi). Auditoriya o'sgach o'zi paydo bo'ladi.

Adversarial review (29 agent, 25 da'vo → 14 tasdiqlangan, `aba2483` da tuzatilgan) uchta kritik nuqson
topdi: sotilgan slot gate'ni o'tib bo'lmas qilardi, 0016 migratsiyasi Postgres'da ishlamasdi, va doimiy
menyu tugmalari hech qachon mos kelmasdi. Batafsil — o'sha commit xabarida.

### Supersedes / to'ldiradi

- **ADR-022** — uch segmentli onboarding saqlanadi, lekin sovuq segment mazmuni #1/#13/#20 bo'yicha
  qayta yoziladi (tushuntirish emas, harakat).
- **ADR-011** — PLAY chegarasidagi gate tasdiqlandi (#2).
- **BUSINESS.md §18.4** — premium nima berishi #17 bilan aniqlashtirildi (gate'ni chetlab o'tadi).

## Addendum (2026-12-10): hamkor gate'i sozlangan kanalni ham talab qiladi

Owner qarori: CHANNEL_GATED titul bot va saytda bir xil ro'yxatni talab qiladi — avval sozlangan kanal
(`ENTITLEMENT_CHANNEL_ID`, `0` bo'lsa yo'q), so'ng tomoshabinga sotilgan hamkor slotlari (ko'pi bilan 3).
Ro'yxat `app/gate_slots.py::required_gate_channels` da yagona; bot va sayt shu funksiyadan foydalanadi.

- Hamkor slotlari sotuv inventari bo'lib qoladi: kanal sotilmagan bo'lsa ham u gate'da qoladi.
- Premium, FREE_PUBLIC, anonim va LOGIN yo'llari o'zgarmaydi; `entitlement.py` mantig'i o'zgarmaydi.
- Hamkor hisobi (`joins_count`) faqat haqiqiy qo'shilishlarda oshadi, har bir shaxs uchun bir marta.
- Ommaviy repo matni neytral: kanal nomi va havolasi ko'rsatiladi, ichki sozlamalar ko'rsatilmaydi.
- `ENTITLEMENT_CHANNEL_ID` o'rnatilgan, `ENTITLEMENT_CHANNEL_URL` bo'sh bo'lsa, ilova ogohlantirish yozadi
  va admin diagnostikasi `url_configured=False` ko'rsatadi.

Oldingi qoida ("sotilgan hamkor kanali sozlangan kanal o'rnini bosadi") bekor qilindi.

Qo'shimcha qoidalar (2026-12-10, 0008.125):
- Bot hamkor kanalda admin huquqini yo'qotsa (aniq javob: chiqarilgan, kanal yo'q, bot admin emas), slot
  `is_active=False` bo'ladi va adminlarga bitta xabar boradi. Faqat aniq javobda; tarmoq xatosi, timeout yoki
  FloodWait'da slot o'chirilmaydi. Hisob yozuvlari (`gate_slot_joins`, `joins_count`) tegilmaydi.
- Telegram a'zolikni tekshira olmasa, film berilmaydi va tomoshabinga "qayta urinib ko'ring" matni yuboriladi;
  "a'zo emassiz" deyilmaydi (`membership_check_failed`). Cooldown'da kutish matni yuboriladi.
- Qo'shilish hodisasi tomoshabinning a'zolik holatini o'zgartiradi: shu zahoti qayta bosganda cooldown
  qo'llanmaydi, yangi tekshiruv bo'ladi.
- Ro'yxat har tekshiruvda qayta o'qiladi: tugagan slot talab qilinmaydi, yangi sotilgan slot darhol qo'shiladi.
