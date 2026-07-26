# Cinema frontend — 3 konsept taqqoslashi (design spec)

> Status: **APPROVED** (2026-07-26, PO). Metod: `superpowers:brainstorming`.
> Natija: uchta ishlaydigan React konsepti, PO bittasini tanlaydi, qolgan ikkitasi o'chiriladi.

## Muammo

`docs/design/TEZKINO-DESIGN.md` bugun LOCKED qilindi (D1–D7: qora canvas + sirlangan ko'k-yashil + Archivo
Condensed + film kodi shtampi). Lekin `platform/cinema` hali ham **eski palitrada** ishlaydi:
`#f5f4ed` parchment + `#c96442` terracotta + Newsreader serif — ya'ni CLAUDE.md ⛔ deb belgilagan
aynan o'sha AI-slop to'plami. 3058 qatorlik `styles.css` shu palitraga bog'langan.

Dizayn hujjati bir yo'nalishni tanlagan, lekin u **yagona sinalgan yo'nalish**. Katalog 13,597 ta film —
bu hajm rail-asosli "streaming kanali" grammatikasiga mos keladimi yoki yo'qmi, hech kim tekshirmagan.
Funnel esa `Instagram reel → film kodi → bot → gate → watch` — kod mahsulotning markazida, lekin UI'da
u hozir ikkinchi darajali meta maydon.

Shuning uchun bitta migratsiya o'rniga **uchta raqobatlashuvchi konsept** quriladi va PO real ilovada
solishtirib tanlaydi.

## Qamrov

**Ichida:** Browse (`/`) · Title/detail (`/title/:id`, `/code/:numericId`) · Watch (detail ichidagi player).
Bu uchtasi konsept xarakterini to'liq ko'rsatadi.

**Tashqarisida (lekin buzilmaydi):** `/search`, `/favorites`, `/continue`, `/live`. Ular yangi tokenlarni
meros qilib oladi va ishlashda davom etadi, ammo har konseptda maxsus qayta loyihalanmaydi. G'olib
tanlangach to'ldiriladi.

**Umuman tashqarisida:** backend, bot, Mini App logikasi, ma'lumot modeli, `core/`. Bu **faqat view qatlami**.

## Arxitektura — nima umumiy, nima farq qiladi

Uchala konsept ham bir xil ma'lumot qatlamini qayta ishlatadi. Farq faqat view'da.

### O'zgarmaydigan qatlam (uchala konseptda bir xil)

`src/lib/` ichidagi sof mantiq — hech bir konsept bularni o'zgartirmaydi:

| Fayl | Vazifa |
|---|---|
| `api.ts` | Barcha endpoint'lar va TS tiplari (`CatalogItem`, `CatalogDetail`, `TicketResponse`, `TicketError`, …) |
| `gate.ts` | Gate qarori — sof, DOM'siz. `gateMessage` / `gateActions` |
| `format.ts` | `metaLine`, `formatViews`, `splitBilingual`, `formatClock`, … — sof |
| `browseParams.ts` | URL-query filtr kodeki — sof |
| `recommendations.ts` | `topGenre`, `seenIds` — sof |
| `hls.ts` | `attachMediaSource`, `isHlsUrl`, blocked-football aniqlash |
| `resume.ts` · `favorites.ts` | localStorage store + server mirror |
| `quality.ts` · `identity.ts` · `telegram.ts` · `analytics.ts` | Sifat, auth, TG ko'prik, telemetriya |

**Majburiy shart:** mavjud 6 ta test fayli (`gate` 13, `analytics` 5, `recommendations` 10, `resume` 5,
`format` 5, `hls` 2 case) har konseptda **o'zgarishsiz yashil** qolishi kerak. Bu view qatlami mantiqqa
sizib kirmaganini isbotlaydi.

### O'zgaradigan qatlam

`src/styles.css` (to'liq qayta yoziladi), `src/components/*`, `src/pages/*`, `src/App.tsx` (route shell),
va UI'ga bog'langan uchta lib: `theme.ts` (light tema olib tashlanadi), `tone.ts` (gradientlar), `taxonomy.ts`
(SVG path'lar).

### Umumiy sifat poli — tanlov emas, majburiyat

Uchala konseptda ham:

- **AI-slop taqiqi:** krem/parchment fon + serif display + terracotta; Inter + binafsha gradient;
  qora + neon cyan / kislotali yashil. Netflix klonlash (`#000` + `#e50914`) ham taqiq.
- **Kontrast:** asosiy matn ≥ 4.5:1, 12px+ meta ≥ 3:1.
- **Fokus:** har interaktiv elementda ko'rinadigan fokus halqasi; poster kartochkasi klaviatura bilan yuriladi.
- **Motion:** `prefers-reduced-motion: reduce` → hover lift va transition'lar o'chadi.
- **Poster:** 2:3 nisbat; poster yo'q bo'lsa neytral kulrang + sarlavha (rangli placeholder yo'q).
- **Kartochkada taqiqlanadi:** SEO sarlavha (`… 2026 Uzbek tilida … tas-ix skachat`), kontent turi janr
  sifatida (`TREYLER`, `XORIJ`).
- **Bitta aksent:** sahifada bir vaqtda bitta aksent obyekti. `--live` qizil **faqat** jonli efir uchun.
- **Shriftlar self-hosted** (`@fontsource`), CDN yo'q — CSP xavfsiz.
- Hardcode hex yo'q: har rang token orqali. Hozirgi kodda `TopBar.tsx:140`, `PosterCard.tsx:17,23`,
  `LivePage.tsx:61`, `tone.ts:9-16` va `styles.css` ning ~90 ta literal'i tozalanadi.

---

## Konsept A — «Afisha» · poster zali

**Gipoteza:** *Poster yagona yorug'lik manbai. Foydalanuvchi o'qimaydi — skanlaydi.*

TEZKINO-DESIGN.md ning D1–D7 yo'nalishi to'liq amalga oshirilgan holi. Baseline — u bilan qolgan ikkitasi
taqqoslanadi.

**Tokenlar** (hujjatdan o'zgarishsiz): canvas `#0c0d0f`, surface `#16181c` / `#1f2228`, line `#2a2e35`;
matn `#f2f4f6` / `#a8afb8` / `#6b727c`; aksent `#17a2a0`, hover `#22c4c1`, ink `#04211f`; live `#e0453c`;
radius `4px` / `8px`; **Archivo Condensed** (display) + **Manrope** (body) + **JetBrains Mono** (kod).

**Browse:** 56px ingichka top bar (logo · qidiruv · ikonlar) → to'liq kenglikdagi hero (`useRandomCatalog`,
pastki 40% gradient, sarlavha 48–64px condensed, `[▶ Tomosha] [+ Ro'yxatga] [KOD]`) → **ekran chetigacha**
rail'lar. Sidebar yo'q. Janr/yil filtrlari bosh sahifadagi grid'dan filtr sheet'iga ko'chadi.

**Kartochka:** ramkasiz 2:3 poster, radius 4, ostida faqat sarlavha + yil; hover'da ko'tarilish.
Kod — poster'ning pastki-chap burchagida **bilet shtampi**: monospace, katta harf, `letter-spacing: .08em`,
ko'k-yashil hoshiya, yarim shaffof qora fon.

**Title:** kinematik — katta backdrop, sarlavha condensed display'da, kod kattalashadi va **bosilganda
nusxalanadi**. Player pastda inline.

**Watch:** canvas allaqachon qorong'i — `--watch-*` alohida tokenlari kerak emas. Player full-bleed 16:9,
minimal chrome, sifat tab'lari faqat 1 tadan ko'p variant bo'lsa.

**Xavf:** eng tanish grammatika → eng kam esda qoladigan. 13k katalogda rail'lar ~40 tasini ko'rsatadi.

---

## Konsept B — «Kod» · bilet kassasi

**Gipoteza:** *Odam Instagram'dan kod bilan keladi. Sayt kodni kutayotgan bo'lishi kerak, katalogni ko'z-ko'z
qilmasligi.*

Funnel'ning o'zi interfeysga aylanadi. Kod — meta maydon emas, **mahsulotning asosiy obyekti**.

**Tokenlar:** sovuq siyoh `#0d1014`, surface `#151a20` / `#1d242c`, line `#2b333d`;
matn `#eef2f5` / `#9aa6b2` / `#67727e`; aksent **signal-amber** `#e8a13a`, hover `#f7bb5c`,
ink `#1a1102`; live `#e0453c`. Radius `2px` (bilet — deyarli to'g'ri burchak).
Display **JetBrains Mono** (sarlavhalar ham monospace — transport/kassa tili), body **Manrope**.

**Browse:** hero yo'q. Sahifa markazida **bitta buyruq qatori** — `Kod yoki nom kiriting`:
- faqat raqam → to'g'ridan `/code/:numericId`
- matn → jonli qidiruv natijalari
- `/` tugmasi fokuslaydi, ↑↓ natijalarda yuradi, Enter ochadi

Ostida katalog — ikkilamchi, zich, kod bilan boshlanadigan qatorlar.

**Kartochka:** kod dominant (katta monospace), poster kichikroq va ikkinchi darajali. Perforatsiya chekkasi
motivi (bilet uzilgan qirrasi).

**Title:** **bilet sifatida** taqdim etiladi — kod tepada juda katta, perforatsiya chizig'i, keyin tafsilotlar.

**Watch:** player seans sifatida ramkalanadi; kod header'da shtamp bo'lib qoladi.

**Xavf:** kodsiz kelgan yangi foydalanuvchi uchun sovuq. Faqat funnel to'g'ri ishlasa g'alaba qiladi.

---

## Konsept C — «Arxiv» · zich katalog

**Gipoteza:** *Bizda kutubxona bor, kanal emas. Foydalanuvchiga 10 ta tavsiya emas — kesib olish asboblari kerak.*

13,597 raqamiga halol javob.

**Tokenlar:** grafit `#101113`, surface `#191b1e` / `#212429`, line `#26292d`;
matn `#f5f5f4` / `#a3a5a8` / `#6e7175`.
**Aksent — rang emas, inversiya.** Interfeys akromatik: tanlangan/aktiv holat = oq to'ldirish + qora matn
(`#f5f5f4` / `#101113`). Ekrandagi yagona rang manbai — **posterlar**. Bu C ni A va B dan bir qarashda
ajratadi. `--live` qizil semantik istisno bo'lib qoladi.
Radius `3px`. **IBM Plex Sans** (display+UI, arxiv/texnik tili, kirill kuchli) + **IBM Plex Mono**
(raqamlar, kod). Manrope ishlatilmaydi — C ning tipografik ovozi butunlay boshqa.

**Browse:** hero yo'q, rail yo'q. Chapda doimiy filtr paneli (janr · yil · til · tur · sifat · reyting) →
o'ngda **zich grid**: 1440px'da 7–9 ustun, cheksiz scroll, tepada yopishqoq natija soni + sort.
Filtr URL'da yashaydi (mavjud `browseParams.ts` shuni allaqachon qiladi).

**Kartochka:** poster + ixcham meta qatori (yil · sifat · reyting), kod monospace'da kichik.

**Title:** ikki ustunli **dosye** — chapda poster + faktlar jadvali, o'ngda sinopsis + player. Ma'lumotga boy.

**Watch:** player sahifa ichida, immersiv emas — natijalarga qaytganda filtr va scroll holati saqlanadi.

**Xavf:** "issiq" his yo'q — mahsulot ma'lumotlar bazasiga o'xshab qolishi mumkin.

---

## Taqqoslash mexanikasi

**Branch va worktree** — har konsept izolyatsiyada, asosiy ish katalogiga tegilmaydi
(u yerda Cursor agentining commit qilinmagan ishi bor: `PosterCard`, `ContentRail`, `DetailView`,
`Sidebar`, `BrowsePage`, `api.ts`, `browseParams.ts` — 189 qo'shimcha qator).

| Konsept | Branch | Worktree | Port |
|---|---|---|---|
| A «Afisha» | `feature/cinema-concept-a-afisha` | `.claude/worktrees/concept-a` | 5181 |
| B «Kod» | `feature/cinema-concept-b-kod` | `.claude/worktrees/concept-b` | 5182 |
| C «Arxiv» | `feature/cinema-concept-c-arxiv` | `.claude/worktrees/concept-c` | 5183 |

Uchalasi ham `main@8c474bf` dan boshlanadi.

**Ma'lumot manbai:** lokal backend ishlamayapti (`:8000` da boshqa ilova). Uchala worktree ham
`VITE_PROXY_TARGET=https://tezkino.bugvector.uz` bilan **prod API** ga proxy qiladi — bir xil real
13,597 ta film, bir xil sharoit. Watch gate brauzerda `login` talab qiladi (initData yo'q) — bu kutilgan
va gate UX ham taqqoslash predmeti.

**Har konsept uchun tayyorlik mezoni:**

1. `npm run build` (`tsc && vite build`) xatosiz o'tadi
2. `npm test` — 6 fayl, 40 case yashil
3. Browse · Title · Watch real ma'lumot bilan ishlaydi
4. Qamrovdan tashqari 4 ta route (`/search`, `/favorites`, `/continue`, `/live`) yiqilmaydi
5. Kontrast va fokus poli bajarilgan (`accessibility` skill bilan tekshiriladi)
6. Kodda hardcode hex yo'q — hammasi token orqali

**Tanlov:** PO uchala portni birdan ochib solishtiradi. G'olib `main` ga birlashadi,
`TEZKINO-DESIGN.md` g'olibga qarab qayta yoziladi (D1–D7 tasdiqlanadi yoki almashtiriladi),
qolgan ikki branch va worktree o'chiriladi.

## Nima qilinmaydi (YAGNI)

- Light tema — uchala konseptda ham yo'q (D1 qarori barcha konseptlarda saqlanadi: bitta canvas)
- Yangi mahsulot xatti-harakati — hech bir konsept yangi funksiya qo'shmaydi, faqat mavjudini boshqacha
  taqdim etadi. Yangi funksiya PO tasdig'isiz kiritilmaydi (CLAUDE.md biznes gate)
- Komponent test'lari — mavjud sof-mantiq testlari yetarli; g'olib tanlangach qo'shiladi
- Storybook, design token generator, Penpot sinxroni
- Qamrovdan tashqari 4 ta route'ni har konseptda qayta loyihalash
