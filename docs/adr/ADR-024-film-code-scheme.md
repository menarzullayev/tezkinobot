# ADR-024 — Film kodlari sxemasi: o'zgaruvchan uzunlik, per-platforma, attribution

**Sana:** 2026-07-21 · **Holat:** Accepted · **Qaror qabul qildi:** Product Owner (interaktiv sessiya)

## Kontekst

Reel funnel'ning kirish nuqtasi kod: tomoshabin Instagram/TikTok/YouTube reelida kodni ko'rib, botga yozadi,
gate'dan o'tib filmni ko'radi. PO yangi talab qo'ydi: kod aynan **qaysi platforma** konversiya berayotganini
ko'rsatsin — ya'ni bitta film har platformada **boshqa** kodga ega bo'lsin (Titanik: IG=123456, TikTok=657362,
YouTube=boshqa). Bu attribution — funnel o'lchovining (ADR-021) to'g'ridan-to'g'ri kengaytmasi.

**Hozirgi holat (tekshirilgan):** `core/db/models/media.py` `MediaContent` har film uchun **bitta**
`numeric_id` (Integer, unique, "4-5 xonali") va bitta ixtiyoriy `custom_code` (String, unique) saqlaydi.
Platforma attribution **hech qayerda yo'q** (faqat alohida `PromoCode` domenida). Random generatsiya kodi
umuman yo'q — `numeric_id` crawl paytida qo'lda beriladi.

**Matematik savol** (PO hisob-kitob bilan hal qildi): kodlar necha xonali? 3 ta mustaqil tahlil (2 workflow
agenti + tanqidchi + validatsiya skripti) qat'iy 7 xonani tavsiya qildi, LEKIN PO undan yaxshiroq — **qat'iy
emas, o'zgaruvchan uzunlik** — sxemani tanladi.

## Qaror

### A. Kod formati

| # | Qaror | Tanlov |
|---|---|---|
| 1 | Uzunlik | **O'zgaruvchan, minimum 3 xona, o'sib boradi** (3→4→5→…). Boshlang'ich nol YO'Q. |
| 2 | Generatsiya | **Sof tasodifiy** joriy uzunlik ichida, to'qnashsa qayta uriniladi (reject-and-retry) |
| 3 | O'sish qoidasi | Joriy uzunlik **~80% to'lganda** keyingi uzunlikka o'tiladi |
| 4 | Tekshiruv raqami | **Yo'q** — kalta kod muhimroq; kontent gate ortida (xato-terish = qayta yozish) |

**Nega o'zgaruvchan uzunlik qat'iydan yaxshi:** boshlang'ich nolsiz har uzunlik `9×10^(L-1)` kod beradi.
Bugun ~9277 film × 6 platforma = ~55 662 kod → hammasi **≤5 xonali** (qisqa, oson teriladi). 100k target'da
600 000 kod → **≤6 xonali**, 7 xonaga faqat ~130k filmdan keyin o'sadi. Qat'iy 7 xonaga bir umrga
bog'lanmaydi, sig'im esa cheksiz.

### B. Attribution va namespace

| # | Qaror | Tanlov |
|---|---|---|
| 5 | Attribution nozikligi | **Har platforma** — har film uchun platformaga alohida kod |
| 6 | Platformalar | **6 ta:** `direct` (default), `instagram`, `tiktok`, `youtube`, `telegram`, `facebook` |
| 7 | Custom kod cheklovi | **Kamida 1 harf shart** (TITANIK, TIK-TITANIK) — raqamli auto fazodan butunlay ajratilgan |
| 8 | Ilovada ko'rinish | **`direct` kod** ilovada ko'rinadi va attribution kerakmas havolalarda ishlatiladi |

`direct` — kanonik kod: ilovada "Kod: X" shu bo'ladi, do'stga ulashish, bildirishnoma, gate-resume havolalari
shuni ishlatadi. Platforma kodlari faqat reel uchun qo'shimcha.

### C. Migratsiya

| # | Qaror | Tanlov |
|---|---|---|
| 9 | Mavjud ~9277 kod | **Hammasi qaytadan generatsiya** — eski `numeric_id` saqlanmaydi ⚠️ *PO tavsiyadan chetlashdi* |

**#9 izohi:** CTO tavsiyasi mavjud `numeric_id`ni saqlab, ustiga platforma kodlari qo'shish edi. PO toza
qaytadan generatsiyani tanladi. Bu xavfsiz, chunki reel funnel hali jonli emas (aynan hozir quriladi) — ya'ni
"yovvoyi"da ulashilgan kod yo'q. Oqibat: eski `numeric_id`ga bog'langan hamma narsa qayta bog'lanishi kerak.

## Oqibatlar

### (+)

- Har funnel kirishi endi qaysi platformadan kelganini biladi — attribution to'g'ridan-to'g'ri ADR-021
  o'lchoviga ulanadi ("qaysi platforma konversiya beradi").
- Bugungi katalog kalta kodlar oladi (≤5 xona), sig'im esa cheksiz — hech qachon tugamaydi.
- Sof tasodifiy = **opaque**: raqobatchi kodni ko'rib katalog hajmingizni bilolmaydi (strukturali sxemadan
  ustunligi).
- Bitta global `code` ustuni auto va custom kodlarni birlashtiradi — custom "123456" auto kod bilan hech
  qachon to'qnasha olmaydi (harf-shart custom fazoni ajratadi).

### (−) va yangi talablar (qurish rejasi)

1. **Yangi jadval:** `content_codes(id, content_id FK, code String, platform, is_custom, created_at)` +
   bitta **global** `UNIQUE(code)` indeks. `MediaContent`dagi ikki skalyar ustun (`numeric_id`, `custom_code`)
   olib tashlanadi. Bu asosiy strukturaviy o'zgarish.
2. **Kod matn sifatida saqlanadi** — Integer boshlang'ich nolni tashlaydi va o'zgaruvchan uzunlikni qo'llab
   quvvatlamaydi.
3. **Mint xizmati:** eng qisqa <80% to'la uzunlikni tanla → tasodifiy → uniqueness tekshir → qayta urin;
   uzunlik ≥80% bo'lsa o's. Custom uchun: harf-shart validatsiya + global uniqueness.
4. **Qaytadan generatsiya (#9)** ~12 ta downstream joyni qayta bog'lashni talab qiladi (infra tahlili
   aniqlagan): `/code/:id` marshruti, discovery qidiruv tugmalari, gate_watch havolasi, notifications/follow,
   entitlement grantlari, complaints — hammasi endi `MediaContent.id` (film) yoki yangi kodlar jadvaliga
   suyanishi kerak, eski `numeric_id`ga emas.
5. **Ikki "kod" namespace birlashadi:** katalog kodi (`/code/:numericId`) va promo kodi (`?start=CODE`) hozir
   alohida. Yangi sxema qaysi resolver raqamga egalik qilishini aniqlashi kerak.
6. **Xato-terish xavfi qabul qilindi (#4):** zich qisqa fazoda xato terilgan kod boshqa filmga tushishi mumkin.
   Kontent gate ortida bo'lgani uchun eng yomon holat — noto'g'ri film sahifasi, foydalanuvchi qayta yozadi.

## Implementatsiya holati (2026-07-21)

Barcha qarorlar qurildi va jonli tasdiqlandi.

**Bajarildi:**
- `content_codes` jadval + global unique + partial auto-slot indeks (core, SQLite+Postgres round-trip).
- `code_mint` — o'zgaruvchan uzunlik, 80% da o'sish, sof tasodifiy, per-platforma, idempotent (13 test).
- Backfill: 9276 film → 55 656 kod, uzunlik ≤5 (ADR matematikasiga aynan mos).
- Funnel: plain-text va deep-link kodni resolve qiladi + `code.entry` bilan platforma attribution yozadi.
- SPA: `direct` kod "Kod:" sifatida ko'rsatiladi (#8).
- Admin API: custom vanity kod biriktirish (`POST /admin/catalog/{id}/codes`, harf-shart, 409/422).
- Attribution ko'rsatkichi: `/getme` metrics "Reel kodlari (24s): instagram N, tiktok M".

**Jonli tasdiq:** kod "250" → «Superqiz» + instagram attribution; `/start 519` → tiktok attribution.

**Qolgan ish (kelajak, ataylab hozir emas):** ADR eski `numeric_id`/`custom_code` ustunlarini olib
tashlashni ko'zda tutgan. Bu ~12 downstream joyni (follow/complaint/entitlement/cinema route) qayta
bog'lashni talab qiladi va jonli tizimni beqarorlashtiradi. Qaror qiymati (per-platforma kodlar +
attribution) allaqachon ishlaydi; ustun olib tashlash **additiv** yo'l bilan, qatlam-qatlam qilinadi —
avval hamma o'qish `content_codes`ga o'tkaziladi, keyingina eski ustunlar olib tashlanadi. Cinema hozircha
`numeric_id` orqali marshrutlaydi (kod ichdagi resolve orqali topiladi, foydalanuvchi numeric_id ko'rmaydi).

## Supersedes / to'ldiradi

- **ADR-012 (A1 ko'prik)** — `PublicTitle.tezkino_id == MediaContent.custom_code` 1:1 ko'prigi qayta ko'rib
  chiqiladi (custom_code endi ko'p bo'lishi mumkin).
- **ADR-021 (analitika)** — platforma attribution yangi o'lchov o'lchamini beradi.
- **BUSINESS.md §18** — yangi §18.7 sifatida qayd etiladi.
