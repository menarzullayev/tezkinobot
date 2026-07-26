> ⛔ **RAD ETILGAN TAKLIF — amalga oshirilmadi.**
>
> Bu hujjat 2026-07-26 da "LOCKED" deb yozilgan qora-canvas yo'nalishini saqlaydi.
> O'sha kuni uchta to'liq ishlaydigan konsept qurilib taqqoslandi (A «Afisha» — aynan shu
> hujjatning yo'nalishi, B «Kod», C «Arxiv») va **PO uchalasini ham rad etdi** — mahsulot
> mavjud parchment/terracotta dizaynida qoldi.
>
> Kod uchun manba EMAS. Amaldagi dizayn tizimi: `docs/design/TEZKINO-DESIGN.md`.
> Konseptlar: `feature/cinema-concept-{a-afisha,b-kod,c-arxiv}` branch'lari.
> Spec: `docs/superpowers/specs/2026-07-26-cinema-frontend-concepts-design.md`.

---

# Tezkino Design System

> Status: **LOCKED** (2026-07-26). D1–D7 qaror qilindi. Kod shu hujjatga ergashadi, aksincha emas.
> Metod: Anthropic `frontend-design` skill — avval token tizimi, keyin kod.
> ⚠️ `claude-reference-DESIGN.md` **manba emas** — u Anthropic brendining tavsifi. Dizayn qarori uchun ishlatilmaydi.

## Product brief (locked)

| | |
|---|---|
| **Mahsulot** | Tezkino — o'zbek tilida tarjima kinoteatr (web SPA · Telegram Mini App · bot) |
| **Auditoriya** | Poster bo'yicha skanlaydi, 3 soniyada tanlaydi, darhol ko'radi |
| **Yuzalar** | Browse · Detail · Watch · Bot/Mini App |
| **Funnel** | Instagram reel → **film kodi** → bot → gate → tomosha |
| **v1 dan tashqarida** | Light tema · TV klient · Penpot source-of-truth |

---

## Nima uchun eski palitra bekor qilindi

Eski token to'plami — `#f5f4ed` parchment + `#c96442` terracotta + Newsreader serif — **claude.ai brend paletasining o'zi**.
Anthropic'ning rasmiy `frontend-design` skill'i "qochish kerak" ro'yxatining **birinchi bandi** aynan shu:
issiq krem fon + serif display + terracotta aksent. Ya'ni bu uslub AI tomonidan yozilganini bildiruvchi belgi.

Ikkinchi, mahsulot uchun ham xato edi: **och fon poster'ni o'ldiradi.** Kinoteatrda poster yagona rang manbai
bo'lishi kerak; parchment fon ularni yuvib yuboradi. Shuning uchun watch ekrani allaqachon majburan qorong'i
qilingan (`--watch-bg: #141413`) — ya'ni kod o'zi ziddiyatni tan olgan, sayt esa "ikkiga bo'lingan"dek ko'rinardi.

---

## Decision log — YOPILGAN

| ID | Qaror | Tanlov | Sabab |
|---|---|---|---|
| **D1** | Canvas | **Qora-yaqin, neytral** (`#0c0d0f`) — yagona tema, light yo'q | Poster yagona yorug'lik manbai. Bitta canvas'ni yaxshi qilish ikkitasini o'rtacha qilishdan afzal. |
| **D2** | Aksent | **Sirlangan ko'k-yashil** (`#17a2a0`) | Registon koshinidan — madaniy jihatdan bizniki. Netflix qizili ham, neon cyan ham emas. Sovuq ton poster'ning issiq rangi bilan urishmaydi. |
| **D3** | Display shrift | **Siqilgan grotesk** (Archivo Condensed) | Kino afishasining tarixiy tili. Serif = jurnal/adabiyot signali, kino emas. |
| **D4** | Body shrift | **Manrope** (saqlanadi) | Muammo emas edi; kirill + lotin + `o'`/`g'` ni to'g'ri chizadi. |
| **D5** | Signature | **Film kodi — bilet shtampi sifatida** | Bizning yagona o'ziga xos vernacular'imiz. Hech kimda yo'q. Batafsil pastda. |
| **D6** | Kartochka | Radius `4px`, ramkasiz, faqat poster + hover'da ko'tarilish | Zich rail uchun kichik radius. Ramka poster chegarasini ikkilantiradi. |
| **D7** | Harakat | Faqat hover lift + fokus. Rail stagger yo'q | Katalogda skan tezligi > animatsiya. `prefers-reduced-motion` hurmat qilinadi. |

---

## Signature — bitta joyga jasorat

> **Har film o'z kodi bilan yashaydi. Kod — poster ustidagi bilet shtampi.**

Funnel'imiz kod ustiga qurilgan (ADR-024): reel → kod → bot. Kod bizning mahsulotimizning o'ziga xos tili —
uni yashirish o'rniga **birinchi darajali tipografik obyekt** qilamiz:

- Poster'ning pastki-chap burchagida, monospace, katta harf, `letter-spacing: .08em`
- Sirlangan ko'k-yashil hoshiya, yarim shaffof qora fon — bilet perforatsiyasi kabi
- Detail sahifada kattalashadi va **bosilganda nusxalanadi** ("kod nusxalandi")
- Bot va saytda **bir xil ko'rinadi** — bu funnel'ni bir butun qiladi

Qolgan hamma narsa jim: neytral qora, oq matn, bitta aksent. Jasorat faqat shu yerda sarflanadi.

---

## Token to'plami — implementatsiya uchun

```css
:root {
  /* Canvas — neytral, sovuqqa ozgina moyil. Iliq kulrang ishlatilmaydi (u Claude'ning imzosi). */
  --canvas:      #0c0d0f;   /* sahifa foni */
  --surface:     #16181c;   /* panel, modal, rail fon */
  --surface-2:   #1f2228;   /* ko'tarilgan yuza, hover */
  --line:        #2a2e35;   /* ajratgich */

  /* Matn */
  --text:        #f2f4f6;   /* asosiy */
  --text-2:      #a8afb8;   /* ikkilamchi */
  --text-3:      #6b727c;   /* meta, yil, janr */

  /* Aksent — sirlangan ko'k-yashil (Registon koshini) */
  --accent:      #17a2a0;
  --accent-hi:   #22c4c1;   /* hover */
  --accent-ink:  #04211f;   /* aksent ustidagi matn */

  /* Semantik signal — FAQAT jonli efir va yozuv uchun */
  --live:        #e0453c;

  --radius:      4px;
  --radius-lg:   8px;
  --lift:        0 12px 32px -12px rgba(0,0,0,.7);
  --focus:       0 0 0 2px var(--canvas), 0 0 0 4px var(--accent);

  --font-display: 'Archivo', 'Archivo Condensed', system-ui, sans-serif;
  --font-body:    'Manrope', system-ui, -apple-system, sans-serif;
  --font-code:    'JetBrains Mono', ui-monospace, monospace;  /* film kodi uchun */

  --maxw: 1440px;   /* rail'lar keng — katalog zichligi uchun */
}
```

**Diqqat:** `--live` faqat ZO'R TV va jonli efir uchun. Uni "yangi" badge yoki CTA'ga ishlatish taqiqlanadi —
aks holda ikkita raqobatlashuvchi aksent paydo bo'ladi (bu eski UI'ning xatosi edi).

---

## Layout konsepti

```
┌──────────────────────────────────────────────────────────┐
│  ◉ Tezkino      [ qidiruv ]                    ⌂  ☰  ⬤  │  ← ingichka, 56px
├──────────────────────────────────────────────────────────┤
│                                                          │
│   ███████████  HERO — poster to'liq kenglikda            │
│   ███████████  pastki 40% gradient bilan qorayadi        │
│   ███████████  sarlavha siqilgan grotesk, 48–64px        │
│   ███████████  [▶ Tomosha]  [+ Ro'yxatga]     [KOD]     │
│                                                          │
├──────────────────────────────────────────────────────────┤
│  Yangi filmlar                              Barchasi →   │  ← 13px, uppercase, --text-3
│  ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ →           │  ← ekran chetigacha
│                                                          │
│  Seriallar                                  Barchasi →   │
│  ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ ▢▢▢ →           │
└──────────────────────────────────────────────────────────┘
```

Qoidalar:
- Rail'lar **ekran chetigacha** boradi (bo'sh joy bilan o'ralmaydi) — zichlik kinoteatr signali
- Poster nisbati **2:3**, kartochka ostida faqat sarlavha + yil. Janr chip'i kartochkada emas, filterda
- Rail sarlavhasi kichik va jim; **poster gapiradi**
- Sahifada bir vaqtda **bitta** aksent obyekti ko'rinadi (Play tugmasi yoki LIVE, ikkalasi emas)

---

## Anti-patternlar — ship qilinmaydi

**Yangi (AI-slop belgilari):**
- Krem/parchment fon + serif display + terracotta aksent ← *bizning eski holatimiz*
- Inter + binafsha gradient + "AI SaaS" hero
- Qora fon + neon cyan yoki kislotali yashil

**Mahsulot xatolari:**
- Netflix klonlash: sof `#000` + `#e50914` qizil
- Bir nechta raqobatlashuvchi aksent (oltin + terracotta + ko'k)
- Kartochkada SEO sarlavha (`... 2026 Uzbek tilida O'zbekcha tarjima kino Full HD tas-ix skachat`)
- Kartochkada janr sifatida kontent turi (`TREYLER`, `XORIJ`)
- Yopishqoq header + yopishqoq qidiruv rail sarlavhasi bilan to'qnashishi
- Poster'siz kartochka uchun rangli placeholder — neytral kulrang + sarlavha yetarli

---

## Accessibility floor (majburiy)

- Matn kontrasti `--canvas` ustida ≥ **4.5:1** (`--text-3` faqat 12px+ meta uchun, ≥ 3:1)
- Fokus halqasi har interaktiv elementda ko'rinadi — `--focus` tokeni
- `prefers-reduced-motion: reduce` → hover lift va barcha transition o'chadi
- Poster kartochkasi klaviatura bilan yuriladigan, `alt` = film nomi
- Player boshqaruvlari klaviatura bilan to'liq boshqariladi

---

## Implementatsiya bosqichlari

Tokenlar → komponentlar → tozalash. Har bosqich alohida commit.

- [ ] **1.** `platform/cinema/src/styles.css` — `:root` almashtiriladi, light tema olib tashlanadi
- [ ] **2.** Shriftlar — `@fontsource/archivo` + `@fontsource/jetbrains-mono` (self-hosted, CDN yo'q)
- [ ] **3.** `PosterCard.tsx` — 2:3 nisbat, kod shtampi, hardcode `#c96442`/`#faf9f5` olib tashlanadi
- [ ] **4.** `ContentRail.tsx` · `BrowsePage.tsx` — edge-to-edge rail, janr chip'i olib tashlanadi
- [ ] **5.** `DetailView.tsx` — kod kattalashadi, nusxalanadi
- [ ] **6.** `WatchPlayer.tsx` — `--watch-*` tokenlari endi kerak emas, canvas allaqachon qorong'i
- [ ] **7.** Kontrast va fokus auditi — `web-quality-audit` / `accessibility` skill bilan

> **3–6 bosqichlar hozir Cursor agentida.** Ular bo'shagach boshlanadi. 1–2 bosqichni istalgan vaqtda qilsa bo'ladi.

---

## Manbalar

- Anthropic `frontend-design` skill (o'rnatilgan: `frontend-design@claude-plugins-official`)
- `ui-ux-pro-max@ui-ux-pro-max-skill` — uslub va shrift jufti kutubxonasi
- `web-quality-audit` · `accessibility` skill'lari — sifat gate'i
- ADR-024 — film kod sxemasi (signature'ning asosi)
