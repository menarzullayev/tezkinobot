# Tezkino Design System

> Status: **AMALDAGI** (2026-07-26). Bu hujjat `platform/cinema` da **hozir ishlab turgan** dizaynni
> tavsiflaydi — taklif emas, tavsif. Tokenlar `platform/cinema/src/styles.css` dan aynan olingan.
> Kod bilan hujjat farq qilsa — **kod haq**, hujjat yangilanadi.

## Product brief

| | |
|---|---|
| **Mahsulot** | Tezkino — o'zbek tilida tarjima kinoteatr (web SPA · Telegram Mini App · bot) |
| **Auditoriya** | Poster bo'yicha skanlaydi, 3 soniyada tanlaydi, darhol ko'radi |
| **Yuzalar** | Browse · Detail · Watch · Bot/Mini App |
| **Funnel** | Instagram reel → **film kodi** → bot → gate → tomosha |

---

## Decision log — amalda

| ID | Qaror | Tanlov | Izoh |
|---|---|---|---|
| **D1** | Canvas | **Iliq parchment** `#f5f4ed`, `[data-theme='dark']` bilan qorong'i variant `#141413` | Ikki tema ham ishlaydi, `theme.ts` localStorage'da saqlaydi |
| **D2** | Aksent | **Terracotta** `#c96442` (+ `--accent-soft` `#d97757`, qorong'i yuzada `--accent-warm` `#e0a07f`) | Reyting uchun alohida `--gold` `#c9962b` |
| **D3** | Display shrift | **Newsreader** serif (fallback Georgia) | Self-hosted `@fontsource` |
| **D4** | Body shrift | **Manrope** | Kirill + lotin + `o'`/`g'` to'g'ri chiziladi |
| **D5** | Watch ekrani | **Har doim qorong'i**, temadan mustaqil (`--watch-*`) | Poster va video uchun och fon yaramaydi |
| **D6** | Kartochka | Radius `12px` / `8px`, chuqurlik `--ring` halqalari orqali | Og'ir soya emas |
| **D7** | Harakat | Hover lift; `prefers-reduced-motion` hurmat qilinadi | |

---

## Token to'plami — `styles.css:9-71` dan

```css
:root {
  /* Light ("Kunduzgi") */
  --h-bg:      #f5f4ed;   /* parchment — sahifa foni */
  --h-panel:   #faf9f5;   /* ivory — panel, kartochka */
  --h-ink:     #141413;   /* asosiy matn */
  --h-text:    #4d4c48;   /* ikkilamchi matn */
  --h-muted:   #87867f;   /* meta */
  --h-border:  #e6e4d9;
  --h-rule:    #e3e1d6;

  /* Aksent — terracotta */
  --accent:      #c96442;
  --accent-soft: #d97757;
  --accent-ink:  #faf9f5;
  --accent-warm: #e0a07f;   /* qorong'i yuzada / reyting */
  --gold:        #c9962b;

  /* Immersiv watch — HAR DOIM qorong'i, temadan mustaqil */
  --watch-bg:   #141413;
  --watch-surf: #201e1b;
  --watch-line: rgba(255,255,255,.07);

  --radius: 12px;  --radius-sm: 8px;
  --ring:        0 0 0 1px rgba(20,20,19,.10);
  --ring-strong: 0 0 0 1px rgba(20,20,19,.16);
  --shadow-lift: 0 10px 28px -14px rgba(20,20,19,.28);

  --font-display: 'Newsreader', Georgia, 'Times New Roman', serif;
  --font-body:    'Manrope', system-ui, -apple-system, sans-serif;

  --maxw: 1240px;
}

[data-theme='dark'] {
  --h-bg: #141413;  --h-panel: #1c1b19;  --h-ink: #faf9f5;
  --h-text: #b0aea5;  --h-muted: #8a897f;
  --h-border: #2c2b28;  --h-rule: #2c2b28;
}
```

`--canvas`, `--surface`, `--ink`, `--text-2`, `--text-3`, `--border` — eski nomlar, `--h-*` ga alias
(`styles.css:44-53`). Yangi kod to'g'ridan `--h-*` ishlatsin.

> **Diqqat:** `telegram.ts` Mini App chrome rangini `--h-bg` va `--h-panel` dan o'qiydi
> (`syncTelegramChrome`). Bu ikki tokenning nomi o'zgarsa, Mini App header rangi buziladi.

---

## Anti-patternlar — ship qilinmaydi

- **Netflix klonlash:** sof `#000` + `#e50914` qizil
- **Bir nechta raqobatlashuvchi aksent** — terracotta yagona brend rangi; `--gold` faqat reyting uchun
- **Sovuq kulranglar** — har kulrangda iliq (sariq-jigarrang) ohang bo'lsin
- **Inter + binafsha gradient + "AI SaaS" hero**
- **Kartochkada SEO sarlavha** — `… 2026 Uzbek tilida O'zbekcha tarjima kino Full HD tas-ix skachat`
- **Kartochkada janr sifatida kontent turi** — `TREYLER`, `XORIJ`
- **Poster'siz kartochka uchun rangli placeholder** — neytral + sarlavha yetarli
- **Yopishqoq header + yopishqoq qidiruvning rail sarlavhasi bilan to'qnashishi**

---

## Accessibility floor (majburiy)

- Matn kontrasti fon ustida ≥ **4.5:1**; 12px+ meta ≥ **3:1**
- Fokus halqasi har interaktiv elementda ko'rinadi
- `prefers-reduced-motion: reduce` → hover lift va transition'lar o'chadi
- Poster kartochkasi klaviatura bilan yuriladi, `alt` = film nomi
- Player boshqaruvlari klaviatura bilan to'liq boshqariladi

---

## 2026-07-26 — qora canvas yo'nalishi ko'rib chiqildi va rad etildi

Shu kuni muqobil yo'nalish sinaldi: uchta **to'liq ishlaydigan** React konsepti qurilib yonma-yon
taqqoslandi — A «Afisha» (qora `#0c0d0f` + ko'k-yashil `#17a2a0` + Archivo Condensed),
B «Kod» (siyoh + signal-amber, buyruq qatori umurtqa, kod birinchi darajali obyekt),
C «Arxiv» (grafit, akromatik — aksent inversiya orqali, filtr paneli + zich grid).

Uchalasi ham build/test gate'idan o'tgan edi (39/39 test, hardcode hex yo'q, konsol xatosi yo'q),
lekin **PO uchalasini ham rad etdi** — mahsulot shu hujjatdagi parchment tizimida qoladi.

- Konseptlar saqlanadi: `feature/cinema-concept-{a-afisha,b-kod,c-arxiv}` branch'lari va
  `.claude/worktrees/concept-{a,b,c}` worktree'lari
- Rad etilgan taklif matni: `docs/design/rejected/2026-07-26-dark-canvas-proposal.md`
- Spec: `docs/superpowers/specs/2026-07-26-cinema-frontend-concepts-design.md`

**Bu yo'nalish PO qayta ochmaguncha yana taklif qilinmaydi.**

---

## Ochiq masalalar (dizayn emas, lekin dizaynga ta'sir qiladi)

Uchala konsept ustida ishlash paytida topilgan, hozircha **tuzatilmagan**:

1. **`release_year` buzilgan** — ba'zi qatorlarda `numeric_id` bilan almashgan; katalogda 2067-yilgacha
   yillar chiqadi. "Yangi filmlar" ro'yxati shu sababli noto'g'ri saralanadi.
2. **Ingest iflosliklari** — sarlavhada SEO dumi, `genre` ustunida `Xorij`/`Treyler`, tavsifda
   `[xfgiven_…]` CMS qoldig'i, baholanmagan filmlarga `★ 0.0`. Yechim view qatlamida emas, ingest'da.
3. **Posterlar 207×290px** (`/uploads/mini/`) — kattaroq variant serverda yo'q. Hero yoki katta
   poster ishlatadigan har qanday dizayn shunga uriladi.
4. **Katalog soni farqi** — API 9,775 ta qaytaradi, lokal `data/asilmedia/catalog_array.json` da 13,597 ta.
