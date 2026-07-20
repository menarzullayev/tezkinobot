# O'zbek kino-botlari — jonli `/start` kuzatuvi

**Sana:** 2026-07-20 · **Usul:** @menarzullayev va @NarzullayevS akkauntlaridan 10 botga `/start` yuborilib,
xom javob (matn, tugmalar, callback_data, entity, media) yozib olindi. Xom fayllar: [`raw/`](raw/).

**Cheklov:** o'ntala bot ham dialog ro'yxatida allaqachon bor edi, ya'ni bu **chinakam sovuq birinchi
kontakt emas**. Ko'p botlar har `/start`da to'liq ekranni qayta yuboradi, shuning uchun onboarding ko'rinadi,
lekin "sovuq vs qaytgan" segment farqini bu kuzatuv o'lchay olmaydi.

`docs/adr/ADR-020..022` va chuqur qidiruv hisobotini to'ldiradi: o'sha tadqiqot o'zbek bozori bo'yicha
**nol dalil** topgan edi — bu hujjat o'sha bo'shliqni birlamchi kuzatuv bilan yopadi.

---

## Umumiy jadval

| Bot | Faol foydalanuvchi | Gate | Kanal soni | Tekshiruv callback | Pul modeli |
|---|---:|---|---:|---|---|
| [@Maxfiy_kinobot](https://t.me/Maxfiy_kinobot) | **127 495** | ✅ | 6 (maxfiy invite) | `user-channel-ok` | PREMIUM (gate'dan qutulish) |
| [@UZPLAY_TVBOT](https://t.me/UZPLAY_TVBOT) | 36 224 | ✅ | 1 | `checksuv` | VIP SOTIB OLISH |
| [@JoniFilm_Bot](https://t.me/JoniFilm_Bot) | 22 006 | ✅ | **6** | `checkSub` | qimor affiliate reklama |
| [@Tarixiy_Filmbot](https://t.me/Tarixiy_Filmbot) | 15 882 | ❌ | — | — | Balans (kredit) |
| [@Kinobiznesbot](https://t.me/Kinobiznesbot) | 8 397 | ❌ | — | — | VIP / Tekin tarif tanlash |
| [@Kinolashamz_bot](https://t.me/Kinolashamz_bot) | 874 | ✅ | 1 | `check_sub` | — |
| [@kinolarserial97_bot](https://t.me/kinolarserial97_bot) | — | ✅ | 3 | `checkSub\|search` | gate slotini sotish |
| [@kinogold_tv_bot](https://t.me/kinogold_tv_bot) | — | ✅ | 1 | `check_sub` | VIP (obunasiz kirish) |
| [@FilmoroMedia_bot](https://t.me/FilmoroMedia_bot) | — | ❌ | — | — | Premium + Buyurtma |
| [@CineFutbol_bot](https://t.me/CineFutbol_bot) | — | javob yo'q | — | — | — |

---

## 1. Gate universal emas — 10 tadan 6 tasida

Uchtasi (`Tarixiy_Filmbot`, `Kinobiznesbot`, `FilmoroMedia_bot`) **umuman kanal majburlamaydi**. Ular
darhol menyu yoki qidiruvga yo'naltiradi. Ya'ni "hamma majburiy obuna qiladi" degan taxmin noto'g'ri —
bozorda ikkita alohida maktab bor: *gate-birinchi* va *qiymat-birinchi*.

Diqqatga sazovori: gate qo'ymaganlarning ikkitasi pulli modelga ega (Balans, VIP tarif). Ya'ni ular
ishqalanishni **kanalga** emas, **pulga** almashtirgan.

## 2. Asosiy pul modeli: gate'dan qutulishni sotish

To'rt bot buni bir xil qiladi, va matni deyarli bir xil:

> **@Maxfiy_kinobot** — *"...kanallarga obuna bo'lishingiz kerak. 💎 Yoki «PREMIUM» obunasini sotib oling va
> botdan **hech qanday kanallarga obuna bo'lmasdan** cheklovlarsiz foydalaning!"*
>
> **@kinogold_tv_bot** — *"💎 VIP olish (**obunasiz kirish**)"*
>
> **@UZPLAY_TVBOT** — *"❗️ VIP foydalanuvchilar uchun majburiy kanallarga obuna bo'lish **ko'rsatilmaydi**"*

Katalog bepul va pullik foydalanuvchi uchun **bir xil**. Sotilayotgan narsa — kontent emas, operatorning
o'zi yaratgan to'siqdan ozod bo'lish. Bu chuqur qidiruv hind ekosistemasida topgan naqshning aynan o'zi,
va u yerda ham, bu yerda ham mustaqil ravishda paydo bo'lgan.

## 3. Gate slotlari ochiq sotiladi

`@kinolarserial97_bot` operatorining o'z e'loni:

> *"botimizga kanal yo guruh ulamoqchi bo'lsangiz lichkaga yozing **jonli obunachilar bilan to'ldiramiz**"*

`@Maxfiy_kinobot`ning 6 kanali ham **maxfiy invite havolalar** (`t.me/+...`) — ochiq kanal emas, sotilgan
joy. Ya'ni gate reklama inventari.

## 4. `@JoniFilm_Bot` — qimor affiliate

22k foydalanuvchili bot muntazam **stavka reklamasini** tarqatadi: Paripulse, `refpa42156.com` affiliate
havolalari, `JONIFILM` / `JONI777` promo kodlari. Bu yerda kino — qimor trafigini yig'ish vositasi.

`@FilmoroMedia_bot` esa buning aksini qiladi va ochiq yozadi: *"Biz videodagi qimor reklamalariga
qarshimiz uni sayt qo'shgan biz emas"* — ya'ni kontentni reklama joylaydigan saytdan olishini tan oladi.

## 5. Texnik naqshlar

**Enumeratsiya zaifligi tasdiqlandi.** `@Kinolashamz_bot` va uning kloni `@CineFutbol_bot` katalogni
`callback_data: movie_4`, `movie_6`, `movie_167` bilan beradi — **ketma-ket butun son**. Chuqur qidiruv
GitHub kodida topgan naqsh, mahalliy botda ham xuddi shunday.

**Bitta dvijok, ko'p brend.** `@CineFutbol_bot` va `@Kinolashamz_bot` — bir xil xabar formati, bir xil
`movie_N` sxemasi, bir xil `@kinolashamz` manbasi. Ya'ni tayyor dvijok qayta sotilyapti.

**Holat saqlaydigan tekshiruv.** `@kinolarserial97_bot` da `callback_data = "checkSub|search"` — tekshiruvdan
keyin qayerga qaytishni saqlaydi. Bu chuqur qidiruv "eng ko'chirishga arziydigan UX ixtiro" degan naqsh.

**Xavfsizlik nuqsoni — `@FilmoroMedia_bot`.** WebApp URL:
`https://f0069.5fh.ru/filmoro/web.php?user_id=1396503733`
`user_id` — ochiq query parametr, **imzo yo'q**. Istalgan odam raqamni almashtirib boshqa foydalanuvchi
bo'lib kira oladi. Telegram `initData` HMAC ishlatilmagan. Tezkino bu yerda ancha oldinda.

## 6. UX detallari

- **Ism bilan murojaat** — `Kinolashamz`, `kinolarserial97`, `Tarixiy_Filmbot`, `Kinobiznesbot` foydalanuvchi
  ismini ishlatadi (`TEXT_MENTION` entity bilan).
- **Holat indikatori tugmada** — `@UZPLAY_TVBOT` kanal tugmasi oldiga `❌` qo'yadi, ya'ni a'zo emasligi
  ko'rinib turadi.
- **Zamonaviy Bot API** — `@kinogold_tv_bot` custom emoji va `ButtonStyle.SUCCESS`/`PRIMARY` ishlatadi.
- **ReplyKeyboard** — `@Tarixiy_Filmbot` inline emas, doimiy pastki menyu beradi.
- **Ko'rishlar soni** — `@Kinolashamz_bot` "Top kinolar" ro'yxatida `👁 207` kabi ommaviy statistika.
- **"Buyurtma"** — `@FilmoroMedia_bot` da yo'q filmni so'rash tugmasi.
