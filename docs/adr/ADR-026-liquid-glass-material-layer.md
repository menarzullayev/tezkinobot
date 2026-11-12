# ADR-026: Liquid Glass — material qatlami (palitra migratsiyasi EMAS)

**Sana:** 2026-08-11 · **Holat:** Accepted

## Kontekst

PO iOS 26 ning **Liquid Glass** effektini butun Tezkino'ga joriy qilishni so'radi.

Bu talab `CLAUDE.md` dagi qattiq chegaraga tegib turadi: 2026-07-26 da uchta muqobil dizayn
konsepti qurilgan va PO uchalasini ham rad etgan, shundan keyin "palitra/tipografika
migratsiyasi taklif qilinmaydi" qoidasi yozilgan (`docs/design/rejected/2026-07-26-...`).

Ziddiyat faqat ko'rinishda. Apple'ning o'z hujjatida Liquid Glass — **material**: shaffoflik,
sinish (refraction), spekulyar yorug'lik va chuqurlik. U rang palitrasi ham, shrift tizimi ham
emas. Ikkalasi ortogonal o'qlar. Shuning uchun Liquid Glass mavjud parchment/terracotta
palitrasi va Newsreader/Manrope tipografikasining **ustiga** qo'yilishi mumkin — ularning
birortasini o'zgartirmasdan.

## Qaror

1. **Material qatlami qo'shiladi, palitra va shrift tegilmaydi.**
   `platform/cinema/src/styles/glass.css` — yangi qatlam. Undagi har bir rang mavjud
   `--h-*` / `--accent` tokenlaridan olinadi; yangi hex kiritilmaydi, `--font-*` ga tegilmaydi.
   D1–D4 qarorlari (parchment canvas, terracotta aksent, Newsreader, Manrope) kuchda qoladi.
   Bu ADR rad etilgan yo'nalishni qayta ochmaydi.

2. **Apple'ning tarkibiy qoidalari qabul qilinadi**, jumladan cheklovlari ham:
   - Shisha — **navigatsiya qatlami** uchun (top bar, sidebar, menyu, suzuvchi boshqaruv,
     player chrome). **Kontent** (poster kartochkasi, ro'yxat, matn) qattiq (solid) qoladi.
   - Shisha ustiga shisha qo'yilmaydi — ichki elementlar `fill` + rim oladi.
   - **Regular** varianti fon ostidagiga moslashadi; **Clear** varianti media ustida ishlaydi
     va **majburiy** qoraytiruvchi qatlamga ega. Ikkalasi bir yuzada aralashtirilmaydi.
   - Yuza qanchalik katta bo'lsa, material shunchalik qalin.
   - Konsentrik radius: ichki radius = tashqi radius − padding.
   - Tint faqat urg'u uchun (primary CTA, tanlangan chip). Hammasini bo'yash ierarxiyani buzadi.

3. **Sinish (refraction) progressiv yaxshilanish sifatida.**
   `backdrop-filter` ichida SVG filtri faqat Chromium'da ishlaydi, shuning uchun ikki linza
   `@supports` orqali yoqiladi:
   - `#tlg-lens` — keng yuzalar uchun past chastotali fraktal shovqin.
   - `#tlg-bevel` — qat'iy o'lchamli dumaloq boshqaruvlar uchun Snell qonuni bo'yicha
     ray-trace qilingan squircle lab (`scripts/gen_glass_bevel.py` → `lib/glassBevel.ts`).

   Safari, Firefox va iOS WKWebView (ya'ni **Telegram Mini App**) sinishni olmaydi, lekin
   frost + rim + sheen ni to'liq oladi — ko'rinishning asosiy qismi shunda.

4. **Uch kompozit token, `*` da e'lon qilinadi.**
   `--glass-surface`, `--glass-rim-shadow`, `--glass-backdrop`. Sabab: `var()` saqlagan custom
   property **e'lon qilingan joyda** o'rniga qo'yiladi, natija esa allaqachon yechilgan qator
   bo'lib meros bo'ladi. Ularni `:root` da bir marta e'lon qilish `:root` ning alfalarini
   qotirib qo'yadi va `.glass--clear` kabi har qanday element darajasidagi override jim
   ishlamay qoladi (bu xato ish jarayonida aynan sodir bo'ldi va shu tarzda tuzatildi).

5. **Cascade layer'lar: `tlg.material → tlg.variant → tlg.a11y`.**
   A11y gate'lari `.glass--thick` va shu kabilardan specificity yoki `!important` musobaqasisiz
   ustun turishi kerak. Layer tartibi buni hal qiladi. Gate'lar kompozit tokenlarni qayta
   yozadi, shuning uchun bitta qoida butun ilovaga yetadi — birorta selektor sanab
   o'tilmasdan.

6. **A11y majburiy, ixtiyoriy emas.** To'rt gate: `backdrop-filter` yo'q · Reduce Transparency ·
   Increase Contrast · Reduce Motion. Har birida material qattiq yuzaga tushadi.

7. **`platform/web`** (admin + File Manager) o'zining qorong'i/oltin palitrasida shu materialni
   oladi. Uning `.glass-card` klassi — kontent (bir ekranda o'nlab fayl kartochkasi), shuning
   uchun faqat rim + sheen oladi, `backdrop-filter` olmaydi.

8. **Ildizdagi `src/` (vanilla-JS) tegilmaydi** — u 2026-07-16 dagi dastlabki importdan beri
   o'zgarmagan legacy yuza, ADR-006 bo'yicha `platform/` uni almashtiradi.

## Oqibatlar

**(+)** Butun mahsulot bo'ylab bitta material tizimi; ilgari sochilib yotgan 13 ta o'zboshimcha
`backdrop-filter` qiymati o'rniga bitta manba.
**(+)** Palitra va tipografika o'zgarmadi — rad etilgan yo'nalish qayta ochilmadi, `telegram.ts`
o'qiydigan `--h-bg`/`--h-panel` tokenlari joyida qoldi.
**(+)** A11y ilgarigidan kuchliroq: avval `prefers-reduced-transparency` umuman ishlatilmagan edi.
**(+)** Perfomans o'lchandi va yaxshilandi: browse sahifasida `backdrop-filter` elementlari
207 → 35 (poster kartochkasidagi sevimli tugmasi blur'siz, faqat shade + rim), scroll paytida
p95 va max kadr 16.8 ms — tushib qolgan kadr yo'q.

**(−)** Sinish faqat Chromium'da. Mini App (WKWebView) frost + rim + sheen bilan qoladi.
**(−)** `*` da uch custom property — style hisoblash uchun kichik doimiy narx. Zarur bo'lsa
selektorni toraytirish bir qatorlik o'zgarish.
**(−)** Kontent kartochkalari ataylab shishasiz. Bu "hamma joyda shisha" degan intuitiv
kutishga zid, lekin aynan Apple qoidasi va perfomans sababi shu.
**(−)** `platform/web` materialni nusxalaydi (ikki ilova token qatlamini bo'lishmaydi) —
uch custom property uchun Vite root'larini bog'lashdan afzal ko'rildi.
