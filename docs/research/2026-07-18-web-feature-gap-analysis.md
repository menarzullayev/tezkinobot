# Tezkino — Web/Platform Feature Gap Analysis

**Sana:** 2026-07-18
**Metod:** 10 domen bo'yicha internet research (Netflix · Disney+ · YouTube · Prime · Apple TV+ · Kinopoisk · ivi · okko · Wink · START · AsilMedia · Uzmovie · Telegram kino botlari) → **201 ta standart funksiya** aniqlandi, keyin Tezkino kod bazasiga solishtirildi.
**Maqsad:** shunday tizimlarda bo'lishi kutiladigan narsalardan bizda **nima yetishmayotganini** to'liq, prioritetlangan ro'yxat qilish. PO o'qib, kerakli funksiyalarni tanlaydi → implement qilamiz.

---

## Belgilar

| Holat | Ma'no | | Prioritet | Ma'no | | Mehnat |
|---|---|---|---|---|---|---|
| ✅ | Bor | | **P0** | Table-stakes — birinchi | | **S** = kunlar |
| 🟡 | Qisman / backendda bor, UI'da yo'q | | **P1** | Yuqori qiymat | | **M** = 1–2 hafta |
| ❌ | Yo'q | | **P2** | Keyinroq | | **L** = haftalar+ |
| | | | **P3** | Delighter (nice) | | |

> 💰 = **biznes/monetizatsiya qarori** — CLAUDE.md bo'yicha `/product-council` PO gate'idan o'tadi (o'zboshimchalik bilan implement qilinmaydi).

---

## Xulosa (Executive summary)

**Bizda mustahkam poydevor bor:** katalog + janrlar (9,276 film), qidiruv (FTS), watch-flow (HMAC ticket gate + proxy/MTProto), entitlement tizimi (FREE/CHANNEL_GATED/PREMIUM/PAY_PER_FILM), promo-kod, Telegram bot + Mini-App `initData` auth, complaint/takedown, admin CMS, observability. Redizayn + polish tugallandi.

**Eng katta strategik bo'shliqlar (5 ta tema):**

1. **Adaptiv oqim (ABR/HLS) + sifat tanlash** — hozir bitta MP4 oqim. Past-tezlikli O'zbekiston mobil tarmog'ida bu #1 watch-completion drayveri. **Manba ma'lumotida 480/720/1080 sifatlar ALLAQACHON bor** — faqat bittasini ishlatyapmiz.
2. **Server-side foydalanuvchi holati** — favorites/continue **hozir faqat client-side** (localStorage). Backendda `core_resume` bor, lekin web player'ga ulanmagan. Cross-device sinxronizatsiya yo'q → Telegram-native ko'p-yuzali mahsulot uchun asosiy kamchilik.
3. **To'lov + monetizatsiya** 💰 — Payme/Click/Uzcard/Humo va Telegram Stars **yo'q**. Entitlement gate bor, lekin checkout yo'q → pul oqimi ishlamaydi.
4. **Retention/bildirishnoma dvigateli** — yangi film/epizod/continue eslatmalari **yo'q**. Telegram bot (bepul, yuqori-ochilish kanali) bor, lekin trigger/broadcast tizimi yo'q.
5. **Telegram Mini-App native tajribasi** — `themeParams`, MainButton, haptics, fullscreen, CloudStorage, Stars **yo'q** → hozir "webview" his qilinadi, "native" emas.

**Tez g'alabalar (P0/P1, kam mehnat, katta ta'sir):** "Yangi qo'shilgan" + "Top / mashhur" rail'lar · sifat tanlash (ma'lumot tayyor) · katalog kartada entitlement badge · sort UI · favorites/continue'ni serverga sinxronlash · lazy-load rasm · PWA · Telegram deep-link share kartasi.

---

## Bizning kuchli tomonlarimiz (allaqachon bor)

- **Discovery:** browse (tur/janr/yil), FTS qidiruv, janr grid, "O'xshash" rail, tasodifiy hero.
- **Playback:** HTML5 player, HMAC ticket gate (Rule 5), proxy-302 + Telegram MTProto hybrid serving, HTTP Range.
- **Auth/Identity:** JWT, Telegram Mini-App `initData` (HMAC), admin auth, sessiyalar.
- **Monetizatsiya asoslari:** per-title entitlement (4 policy), promo-kod (bot redemption), CHANNEL_GATED.
- **Katalog:** o'zbekcha lokalizatsiya, synopsis (UZ/RU), poster, custom_code, content_type, epizod modeli.
- **Ops:** admin katalog CMS, ingestion pipeline (crawl+ingest), notice-and-takedown, complaint queue, observability/telemetry, TV/folders moduli.

---

## 1. Discovery & qidiruv

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| Ko'p-facet filtrlar (janr/yil/tur) | ✅ | — | — | Til/sifat facet qo'shsa bo'ladi |
| Janr grid | ✅ | — | — | Enrichment'dan keyin ishlaydi |
| "O'xshash" rail (detail) | ✅ | — | — | Janr asosida |
| **"Yangi qo'shilgan" rail** | ❌ | **P0** | S | `created_at` bor, sort qo'llab-quvvatlanadi — faqat rail kerak. O'zbek sayti va'dasi = "har kuni yangi" |
| **"Top / mashhur"  rail (Top 10)** | ❌ | **P0** | S | `views_count` bor — ranked qatorlar. Ijtimoiy-isbot, arzon |
| **Sort UI (yangi/reyting/mashhurlik/A-Z)** | 🟡 | **P0** | S | Backend `sort_by` bor, UI kontroli yo'q |
| **Instant qidiruv autocomplete** | ❌ | **P1** | M | Yozayotganda 5–8 taklif. Mobil'da #1 discovery |
| Rich detail page (cast/trailer/badge) | 🟡 | P1 | M | Synopsis/janr/poster bor; cast/trailer/sifat-badge yo'q |
| Poster low-bandwidth grid (lazy) | 🟡 | **P1** | S | Rasm yuklanadi; lazy-load + o'lcham optimizatsiyasi kerak |
| Fuzzy/typo-tolerant qidiruv | 🟡 | P1 | M | PG'da FTS bor; translit (lotin↔kirill) fuzzy yo'q |
| Telegram inline + deep-link qidiruv | 🟡 | P1 | M | Bot deep-link (start=code) bor; inline @bot qidiruv yo'q |
| Curated to'plamlar / mavzuli hub | ❌ | P1 | M | "90-yillar", "Marvel", "Koreys dramalari" — merchandising |
| Franshiza / seriya guruhlash | ❌ | P2 | M | Sequel/sezon/bir olam — tartibli hub |
| Personalizatsiyalangan home qatorlar | ❌ | P2 | L | Tavsiya dvigateli kerak |
| "Because you watched" tavsiya | ❌ | P2 | L | Watch history + reco |
| Ovozli qidiruv | ❌ | P3 | M | |
| Suhbatli / AI (LLM) qidiruv | ❌ | P3 | M | "kulgili koreys romantik" — differensiator |
| Qisqa-klip (TikTok-uslub) feed | ❌ | P3 | L | Trailer swipe-feed |

## 2. Video playback & player

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| HMAC gate + Range serving | ✅ | — | — | Rule 5 |
| Native player kontrollar (scrubber) | ✅ | — | — | HTML5 native |
| **Sifat tanlash (Auto/1080/720/480 + data-saver)** | ❌ | **P0** | S | **Manbada 480/720/1080 BOR** — faqat bittasi ishlatiladi. Data-sensitiv bozor uchun kritik |
| **Adaptiv bitrate (ABR / HLS)** | ❌ | **P1** | L | Bitta MP4. Past-tezlikda watch-completion #1 drayveri. Transkodlash infratuzilmasi kerak |
| **Server-side resume (cross-device)** | 🟡 | **P0** | M | `core_resume` backendda bor — web player'ga ULA + client bilan sinxronla |
| Keyingi epizod autoplay | ❌ | P1 | M | Serial-og'ir katalog uchun binge-retention |
| In-player epizod navigatsiya | 🟡 | P1 | M | Epizodlar sahifada bor; player ichida + per-epizod watch yo'q |
| **Subtitrlar (VTT, sozlanadigan)** | ❌ | P1 | M | Accessibility + subtitr afzal ko'ruvchilar |
| **Bir nechta audio/dub trek** | ❌ | P1 | L | "Tarjima kino"ning O'ZAK qiymati — studio/dub tanlash |
| Skip intro/recap | ❌ | P2 | M | Timed-metadata kerak |
| Thumbnail scrub (trickplay) | ❌ | P2 | M | Sprite-sheet |
| Playback tezligi (0.5–2x) | 🟡 | P2 | S | Native'da bo'lishi mumkin |
| Picture-in-picture | 🟡 | P2 | S | Native |
| Cast / AirPlay | ❌ | P2 | M | Katta ekran |
| Offline yuklab olish (web) | 🟡 | P2 | L | Hozir Telegram deep-link orqali |
| Resilient playback (auto-failover proxy↔MTProto) | 🟡 | P2 | M | 2 yo'l bor, avto-failover yo'q |
| Saqlangan playback sozlamalari | ❌ | P2 | S | Sifat/subtitr/dub default |
| Gesture/klaviatura kontrollari | 🟡 | P3 | S | |
| Chapters / sahna markerlari | ❌ | P3 | M | |
| HDR / spatial audio | ❌ | P3 | L | Past-tezlikda ikkilamchi |
| Hoverda avtoplay preview | ❌ | P3 | M | |

## 3. Foydalanuvchi akkaunt & profillar

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| Telegram `initData` auth | ✅ | — | — | Mini-App'da |
| Sessiyalar (auth_session) | 🟡 | — | — | Bor; boshqaruv UI'si yo'q |
| **Server-side watchlist (favorites sync)** | ❌ | **P0** | M | Hozir client-only — qurilmalararo yo'qoladi |
| **Cross-surface sync (web↔bot↔Mini-App)** | ❌ | **P0** | M | Bitta identity → favorites/resume/entitlement izchil |
| **Passwordless auth (web'da telefon/OTP yoki TG)** | 🟡 | **P1** | M | Web anonim; TG-login yoki OTP kerak |
| Akkaunt sozlamalari / profil UI | ❌ | P1 | M | Nom/til/reja o'zgartirish |
| Watch history (server, ko'rish/o'chirish) | 🟡 | P1 | M | `core_resume` ~ qisman |
| Bildirishnoma sozlamalari | ❌ | P1 | S | Kategoriyalar bo'yicha opt-in |
| Qurilma boshqaruvi (chiqish) | 🟡 | P2 | M | Sessiyalar bor, UI yo'q |
| Bir nechta profil | ❌ | P2 | L | Uy a'zolari |
| Bolalar profili | ❌ | P2 | L | Multfilm uchun mos |
| Parental kontrol (PIN/maturity) | ❌ | P2 | M | Yosh reytingi kerak |
| OAuth (Google/Apple/Yandex) | ❌ | P2 | M | |
| QR / device-code (TV) | ❌ | P2 | M | |
| Playback default sozlamalari | ❌ | P2 | S | |
| 2FA | 🟡 | P3 | S | TG baseline beradi |
| Profil PIN | ❌ | P3 | S | |
| Concurrent-stream limiti | ❌ | P3 | M | Anti-sharing |
| Akkaunt o'chirish / data eksport | ❌ | P3 | S | Huquqiy/ishonch |
| Referral akkauntga bog'langan | ❌ | P1 💰 | M | Funnel — quyida monetizatsiyada |

## 4. Ijtimoiy & engagement

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| Reyting ko'rsatish (Rating.tsx) | 🟡 | — | — | Ko'rsatish bor, AsilMedia'da ma'lumot yo'q |
| Share (navigator.share) | 🟡 | — | — | Bor; boy TG kartasi emas |
| Complaint/report | ✅ | — | — | Takedown bilan |
| **Telegram deep-link share kartasi** | 🟡 | **P0** | S | Poster+t.me?start= → aynan filmga. Instagram→bot o'sish halqasi |
| **Foydalanuvchi reytingi (yulduz/thumbs)** | ❌ | **P1** | M | Tanlash qadamining #1 drayveri + reco signali |
| **Yangi-epizod / release bildirishnomasi** | ❌ | **P1** | M | Retention (bo'lim 6) |
| **Referral / do'stni taklif** | ❌ | P1 💰 | M | Past-CAC, TG-native. `/product-council` |
| Foydalanuvchi sharhlari (reviews) | ❌ | P2 | M | Kinopoisk differensiatori |
| Izohlar / muhokama | ❌ | P2 | M | TG kanal-comment'ga mos |
| Emoji reaksiyalar | ❌ | P2 | S | TG-native |
| Ijtimoiy-isbot badge (trending/new) | ❌ | P2 | S | Arzon discovery |
| Follow/subscribe (seriya/janr) | ❌ | P2 | M | Bell mexanikasi |
| Kanal + so'rovnomalar | 🟡 | P2 | S | Ops — quyida |
| In-app support/feedback | 🟡 | P2 | S | Complaint bor; support-chat yo'q |
| UGC moderatsiya | 🟡 | P2 | M | Complaint moderatsiya bor |
| Shareable/collaborative watchlist | ❌ | P3 | M | |
| Watch-party (sinxron) | ❌ | P3 | L | |
| Gamifikatsiya (streak/achievement) | ❌ | P3 | M | |
| Loyalty ochkolar | ❌ | P3 💰 | M | |

## 5. Monetizatsiya  💰 (barchasi `/product-council` gate)

> ADR-010 (Hybrid) qabul qilingan, lekin **checkout implement qilinmagan**. Entitlement gate bor, to'lov yo'q.

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| Promo-kod / kupon | ✅ | — | — | promo.py + bot |
| Channel-gated access | ✅ | — | — | CHANNEL_GATED |
| PAY_PER_FILM entitlement | 🟡 | — | — | Policy bor, checkout yo'q |
| **Mahalliy to'lov (Payme/Click/Uzcard/Humo)** | ❌ | **P0** | L | Busiz konversiya nolga tushadi — 90%+ shu rельslar |
| **Telegram Stars (PPV + obuna)** | ❌ | **P0** | M | Mini-App'da yagona Apple/Google-mos yo'l |
| **Obuna rejalari (SVOD)** | ❌ | P1 | L | Asosiy takroriy daromad |
| **Upsell / paywall prompti** | 🟡 | P1 | S | Gate `required_action` beradi; upsell UI yo'q |
| Kartada entitlement badge | ❌ | P1 | S | access_policy bor — kartada ko'rsat (bo'lim 6) |
| PPV rental/purchase checkout | ❌ | P1 | M | Premyera monetizatsiyasi |
| Yillik/uzoq reja chegirmasi | ❌ | P1 | S | |
| Regional pricing (so'm, PPP) | ❌ | P1 | S | |
| Auto-renewal + dunning | ❌ | P1 | M | Involuntary churn |
| Bepul trial | ❌ | P2 | M | Birinchi-konversiya drayveri |
| AVOD (reklama tier) | ❌ | P2 | L | Past-ARPU bozor |
| Rewarded "reklama ko'r → och" | ❌ | P2 | M | Short-drama uslubi |
| Sovg'a obuna / gift-card | ❌ | P2 | M | Cash-in-advance |
| Family / shared plan | ❌ | P2 | M | |
| Cancel/pause + win-back | ❌ | P2 | M | |
| Referral rewards | ❌ | P1 | M | (ijtimoiy bilan) |
| Bundle / hamkor paketlar | ❌ | P3 | L | |
| Coins/wallet balans | ❌ | P3 | M | Micro-purchase |
| Premyera-oyna pricing | ❌ | P3 | S | |

## 6. Katalog & metadata

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| Lokalizatsiyalangan metadata (o'zbekcha) | ✅ | — | — | |
| Related/similar | ✅ | — | — | |
| Janr taksonomiya + filtr | ✅ | — | — | Derived janrlar |
| **Kartada entitlement badge (FREE/lock/premium)** | ❌ | **P0** | S | access_policy bor — play'dan oldin ko'rsat |
| **"Yangi/Premyera" freshness badge** | 🟡 | **P0** | S | HD bor; New/Premyera yo'q (created_at'dan) |
| **Cast / rejissyor / crew** | ❌ | P1 | M | "shu aktyor bilan" discovery + ishonch signali |
| **Audio (dub/ovoz) trek katalogi** | ❌ | P1 | M | Tarjima-kinoning O'ZAK qiymati |
| Trailer / preview video | ❌ | P1 | M | Play'dan oldin baholash |
| Tashqi reyting (IMDb/Kinopoisk) | ❌ | P1 | M | CIS auditoriyasi Kinopoisk'ga tayanadi |
| Poster + backdrop + still gallereya | 🟡 | P1 | M | Faqat poster bor |
| Sezon/epizod ma'lumot modeli (to'liq) | 🟡 | P1 | M | Model bor; AsilMedia epizodlari to'ldirilmagan |
| Rich descriptive metadata (runtime/keyword) | 🟡 | P1 | M | Title/synopsis/yil bor; runtime/teg yo'q |
| Subtitr trek boshqaruvi | ❌ | P2 | M | |
| Yosh / maturity reyting | ❌ | P2 | S | Parental-mode uchun asos |
| Curated to'plamlar (rail) | ❌ | P2 | M | Merchandising |
| Availability window / license | 🟡 | P2 | M | is_published/is_active bor; scheduling yo'q |
| Full-text/fuzzy metadata qidiruv | 🟡 | P2 | M | FTS bor |
| Keyingi-epizod tartibi | ❌ | P2 | M | |
| Awards / trivia | ❌ | P3 | S | |
| Foydalanuvchi rating/review signali | ❌ | P2 | M | (ijtimoiy bilan) |

## 7. Bildirishnoma & retention

> **Umumiy:** foydalanuvchiga bildirishnoma tizimi **umuman yo'q**. Bot (yetkazish kanali) bor, lekin trigger/dvigatel yo'q. Bu — eng arzon retention richagi (TG xabari bepul, yuqori ochilish).

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| Native TG bot/kanal broadcast | 🟡 | **P0** | M | Bot bor; broadcast konsoli/trigger yo'q |
| **Yangi-release alert (katalog)** | ❌ | **P1** | M | Qaytish sababi |
| **Yangi-epizod alert (followed seriya)** | ❌ | **P1** | M | Eng yuqori-intent trigger |
| **Continue/resume eslatma** | ❌ | **P1** | M | Tashlab ketilgan sessiyani qaytaradi |
| Per-title follow/subscribe | ❌ | P1 | M | Aniq targeting signali |
| Bildirishnoma preferences (kategoriya) | ❌ | P1 | S | Anti-spam / ishonch |
| Deep-link (alert→playback) | 🟡 | P1 | S | Deep-link'lar bor |
| "Coming soon — eslat" opt-in | ❌ | P2 | M | |
| Personalizatsiyalangan reco push | ❌ | P2 | M | |
| Haftalik digest | ❌ | P2 | M | Fatigue kamaytiradi |
| Win-back (30/60/90 kun dormant) | ❌ | P2 | M | Reaktivatsiya |
| In-app notification inbox (bell) | 🟡 | P2 | S | Bell UI stub bor |
| Obuna/entitlement muddat eslatmasi | ❌ | P2 | M | Daromad himoyasi |
| Failed-payment dunning | ❌ | P2 | M | Involuntary churn |
| Quiet hours / frequency cap | ❌ | P2 | S | |
| Bildirishnoma analitikasi | ❌ | P2 | M | |
| "Leaving soon" alert | ❌ | P3 | S | |
| Referral/promo bildirishnoma | ❌ | P2 | S | |

## 8. Texnik & platforma sifati

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| Graceful degradation (skeleton/error) | ✅ | — | — | StateViews |
| Signed hotlink (HMAC ticket) | ✅ | — | — | Stream uchun |
| **Lazy-load rasm + katalog virtualizatsiya** | 🟡 | **P0** | S | 9k+ katalog uchun; INP/data tejash |
| **Rasm optimizatsiya (AVIF/WebP + srcset)** | 🟡 | **P1** | S | Poster webp; responsive srcset yo'q |
| **PWA (installable + offline shell)** | ❌ | **P1** | M | Home-screen, tez qayta-ochish |
| **SEO (VideoObject JSON-LD + SSR/meta)** | ❌ | **P1** | L | O'zbek saytlari uchun asosiy organik kanal. SPA — SSR yo'q |
| **To'liq i18n (lotin/kirill + RU)** | 🟡 | P1 | M | UI o'zbekcha; UZ/RU toggle stub |
| Core Web Vitals byudjeti | 🟡 | P1 | M | Vite — ehtimol yaxshi; o'lchov yo'q |
| **Product analytics / funnel telemetriya** | ❌ | **P1** | M | Instagram→code→bot→watch drop-off o'lchanmaydi |
| Frontend error monitoring (Sentry) | 🟡 | P1 | S | Backend observability bor; frontend Sentry yo'q |
| QoE / playback telemetriya | ❌ | P1 | M | Rebuffer/startup/error — qora quti hozir |
| Server-side resume (cross-device) | 🟡 | P0 | M | (bo'lim 2/3 — core_resume ulanmagan) |
| CDN + edge cache (o'z rasm/asset) | 🟡 | P2 | M | Poster asilmedia'dan hotlink |
| Multi-track subtitr/audio (VTT) | ❌ | P1 | M | (bo'lim 2) |
| ABR/HLS + low-bandwidth rung | ❌ | P1 | L | (bo'lim 2) |
| Accessible/WCAG player+UI | 🟡 | P2 | M | Aria qisman; audit yo'q |
| DRM / anti-piracy hardening | ❌ | P3 | L | Token+referrer, Widevine, watermark |
| Playback failover (proxy↔MTProto) | 🟡 | P2 | M | |

## 9. Telegram Mini-App native

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| `initData` auth (HMAC) | ✅ | — | — | webapp_auth |
| Deep-link / start-param funnel | ✅ | — | — | start=code |
| Channel gating (join-to-watch) | ✅ | — | — | CHANNEL_GATED (getChatMember tekshirilsin) |
| **`themeParams` native theming** | ❌ | **P0** | S | Telegram rangi bilan bog'la → "native" his |
| **Fullscreen immersive video** | ❌ | **P0** | S | Mini-App 2.0 requestFullscreen — kino viewport |
| **MainButton (asosiy amal)** | ❌ | **P1** | S | Watch/Unlock/Subscribe — native CTA |
| **Haptic feedback** | ❌ | **P1** | S | Play/unlock/fav — premium his |
| **BackButton + closing-confirm** | ❌ | **P1** | S | Tasodifiy swipe-down → joyni yo'qotmaydi |
| **Telegram Stars to'lov (PPV/premium)** | ❌ | **P0** 💰 | M | (monetizatsiya bilan) |
| Stars obuna (recurring) | ❌ | P1 💰 | M | |
| CloudStorage sync (continue/fav) | 🟡 | P1 | M | (server-sync alternativasi) |
| Inline mode + share sheet | ❌ | P1 | M | Har tomoshabin = distribyutor |
| Referral / invite-to-unlock | ❌ | P1 💰 | M | Inviter id start-param'da |
| Broadcast re-engagement | 🟡 | P1 | M | (bo'lim 7) |
| Home-screen icon (addToHomeScreen) | ❌ | P3 | S | D1/D7 retention |
| Orientation lock (playback) | ❌ | P3 | S | |
| Watch-together / SharePlay | ❌ | P3 | L | |
| Biometric gate (adult/premium) | ❌ | P3 | M | |
| Shareable poster/story kartalar | ❌ | P3 | M | Virallik |

## 10. Admin, ops & moderatsiya

| Funksiya | Holat | Prio | Mehnat | Izoh |
|---|---|---|---|---|
| Content CMS / katalog editor | ✅ | — | — | admin_catalog |
| Ingestion pipeline / bulk import | ✅ | — | — | crawl + ingest |
| Notice-and-takedown / DMCA | ✅ | — | — | hide + suspend serving |
| Complaint / report queue | ✅ | — | — | Complaints admin |
| System health observability | 🟡 | — | — | observability.py |
| **Analytics dashboard (funnel/retention)** | ❌ | **P1** | M | Instagram→watch step-konversiya, D1/D7/D30 |
| **Streaming health / QoE monitoring** | ❌ | **P1** | M | Play-fail % — 2 serving yuzasi |
| **Broadcast / push konsoli** | ❌ | **P1** | M | Segmentli e'lon (bo'lim 7) |
| **Top-content & katalog performance** | ❌ | P1 | S | Eng-ko'rilgan, no-result qidiruv, o'lik inventar |
| **Ingestion QA / validatsiya dashboard** | ❌ | P1 | M | Buzuq URL/poster/stream — play-oldin |
| Subtitr / dub trek boshqaruvi | ❌ | P1 | M | Tarjima-kino o'zagi |
| RBAC + audit log | 🟡 | P1 | M | admin_auth bor; rollar/audit qisman |
| User / entitlement lookup (support) | 🟡 | P2 | S | "to'ladim, ko'ra olmayapman" |
| Feature flags / kill switch | ❌ | P2 | M | Xavfsiz ship / dark-launch |
| Editorial rails builder (homepage) | ❌ | P2 | M | Merchandising |
| Scheduled publish / windowing | ❌ | P2 | M | Premyera drop |
| A/B testing framework | ❌ | P2 | L | |
| Anti-abuse / fraud / piracy monitoring | ❌ | P2 | M | Ticket leak, scrape |
| Content moderation policy (keyword/age) | 🟡 | P2 | M | Takedown bor |
| Duplicate detection (ingestion) | ❌ | P3 | M | |
| Data export / scheduled reporting | ❌ | P3 | S | PO uchun biznes-review |

---

## Prioritetlangan yo'l xaritasi (tavsiya)

### 🟢 Bosqich A — Tez g'alabalar (P0, kam mehnat, ma'lumot allaqachon bor)
Bir necha kunda katta ta'sir; yangi backend infratuzilma deyarli shart emas:
1. **Sifat tanlash** — manbada 480/720/1080 bor, faqat bittasi ishlatiladi → tanlash + data-saver.
2. **"Yangi qo'shilgan" + "Top/mashhur" rail'lar** — `created_at` + `views_count` bor.
3. **Sort UI** — backend `sort_by` bor, kontrol qo'shish.
4. **Kartada entitlement badge + "Yangi/Premyera" badge** — `access_policy`/`created_at` bor.
5. **Telegram deep-link share kartasi** — o'sish halqasi.
6. **Lazy-load rasm** — 9k katalog perf.
7. **Telegram Mini-App `themeParams` + fullscreen** — "native" his (kichik ish).

### 🟡 Bosqich B — Yuqori ta'sir (P0/P1, o'rta mehnat)
Mahsulotni "jiddiy platforma" qiladi:
1. **Server-side favorites + continue (cross-device sync)** — `core_resume` bor, web'ga ula.
2. **To'lov: Payme/Click + Telegram Stars** 💰 — `/product-council` gate → keyin checkout.
3. **Bildirishnoma dvigateli** — yangi film/epizod/continue → bot broadcast + trigger.
4. **Rich detail metadata** — cast, trailer, tashqi reyting (IMDb/Kinopoisk), dub-trek.
5. **Analytics / funnel telemetriya + QoE** — drop-off'ni o'lchash.
6. **Mini-App native** — MainButton, haptics, BackButton, inline share.
7. **PWA + SEO (VideoObject/SSR)** — organik o'sish + retention.

### 🔵 Bosqich C — Poydevor (P1/P2, katta mehnat)
1. **ABR/HLS + low-bandwidth transkodlash** — past-tezlik uchun.
2. **Subtitr + bir nechta dub trek** — tarjima-kino o'zagi.
3. **Tavsiya dvigateli** ("because you watched", personalized home).
4. **Foydalanuvchi profillari + parental/kids.**
5. **Admin dashboardlar** (funnel, top-content, health, broadcast konsoli).
6. **Foydalanuvchi reyting/review/izoh** (UGC + moderatsiya).

### ⚪ Bosqich D — Delighterlar (P3)
Watch-party, gamifikatsiya, AI/ovozli qidiruv, DRM, HDR, story-kartalar, biometrik gate.

---

## Eslatma

- **Monetizatsiya (💰)** belgili har bir band — narх, provayder, trial, referral, reklama — **hech qachon o'zboshimchalik bilan** implement qilinmaydi. `/product-council` kengashi → matritsa → PO qarori → ADR (CLAUDE.md).
- Ushbu ro'yxat **to'liq sanoat standartiga** nisbatan. Hammasini qilish shart emas — PO qaysi bandlar Tezkino strategiyasiga mos kelishini tanlaydi.
- Har implement qilingan funksiya odatdagi pipeline'dan o'tadi (test, review, DoD).

*Manba: 10-domen internet research (201 funksiya) + Tezkino kod bazasi inventarizatsiyasi, 2026-07-18.*
