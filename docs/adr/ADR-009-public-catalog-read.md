# ADR-009: Catalog read endpoints are PUBLIC (public cinema surface)

**Sana:** 2026-07-17 · **Holat:** Accepted · **Manba:** Cinema frontend (Mini App/Web) — CTO qarori · **Bog'liq:** ADR-006, PRODUCT

## Kontekst
Tezkino ikki yuzasi bor: **cinema** (`tezkino.bugvector.uz`) — ommaviy katalog; **library**
(`library.tezkino.bugvector.uz`) — shaxsiy File Manager (auth-gated). Catalog moduli boshida boshqa platform
API'lar kabi **JWT-gated** qilingan edi. Ammo cinema — **ommaviy**: foydalanuvchi login qilmasdan filmlarni
ko'rishi/qidirishi kerak (poster skani → 3 soniyada film). Watch/stream esa allaqachon HMAC-ticket bilan
himoyalangan (public_stream, ADR yo'q — mavjud).

## Qaror
**Catalog READ endpointlari PUBLIC** (autentifikatsiyasiz): `GET /api/catalog`, `/search`, `/random`,
`/code/{n}`, `/{id}`. Faqat **nashr etilgan** kontent (published-only default, ADR-007 security). Watch/stream —
alohida HMAC ticket. Admin write — `ADMIN_TOKEN` (ADR-008). Library (files/folders) — JWT (o'zgarmagan).

Alternativlar: (a) JWT-gated qoldirish — ommaviy cinema UX'ini buzadi (browse uchun login shart bo'lardi); (b)
initData-only (Telegram Mini App) — web cinema'ni chiqarib tashlaydi. (Public read) eng mos: ikkala yuza (web +
mini-app) uchun ishlaydi, watch baribir ticketlangan.

## Oqibatlar
- (+) Cinema frontend (web + mini-app) login'siz katalogni ko'rsatadi (to'g'ri UX).
- (+) Faqat published + published-only default → draft'lar sizmaydi (ADR-007).
- (−) Ommaviy read → scraping/abuse yuzasi. Mitigatsiya: pagination cap (limit≤100, offset≤100k) mavjud;
  rate-limit — **follow-up** (katalog to'lganda / abuse bo'lsa; hozir bo'sh → YAGNI). `docs/process/security-findings.md`.
- Katalog javobida `telegram_file_id` yo'q (security review) — watch manbalari faqat detail.media_files + ticket orqali.
