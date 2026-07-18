# ADR-018: Payments un-defer — credential-free core + kuchaytirilgan xavfsizlik prerequisitelari

**Sana:** 2026-07-18 · **Holat:** Accepted · **Kuchaytiradi:** ADR-014 (model DECIDED, endi build faollashadi)

## Kontekst

ADR-014 (2026-07-18) monetizatsiya modelini HAL QILDI (Hybrid: Stars+Payme+Click, content-credit referral) lekin
build'ni **deferred** qoldirdi. `/product-council` (2026-07-18) un-defer'ni ko'rib chiqdi. PO **credential-free
core'ni HOZIR qurishni** tanladi (jonli Stars go-live keyin, bot ishlaganda). PO'da @tezkinotopbot token bor —
Stars mobil Mini-App'da merchant paperwork'siz ishlaydi (Stars'ning asosiy afzalligi).

Kengash (Architecture + Security linzalari) ADR-014'ning 5 prerequisite'ini tasdiqladi, LEKIN ikkita **yangi,
material** topilma qo'shdi — bular ADR-014'da yetarli spetsifikatsiyalanmagan:

**🔴 (a) Viewer-bound ticket YOLG'IZ YETARLI EMAS.** ADR-014 "sign_play'ga telegram_id qo'shish"ni prerequisite
deb belgilaydi, lekin player HTML5 `<video>` — `/v1/play`ga initData bera olmaydi (`public_stream.py:229` faqat
HMAC sig tekshiradi). URL'dagi telegram_id yolg'iz sharing'ni to'xtatmaydi (butun URL ulashilsa baribir ishlaydi).
**Play-vaqtida mustaqil viewer-proof** (signed cookie / opaque session token, verified telegram_id'ga bog'langan)
kerak. `verify_play` cookie'ning tid'i URL'ning bound tid'iga tengligini talab qilsin.

**🔴 (a′) VETO: proxy-redirect manbalar paid bo'lolmaydi.** `play_title` `source_type=='proxy'` titullarni RAW
ochiq crawl URL'iga auth'siz 302 qiladi (`public_stream.py:243-253`, kod izohi hotlink haqida ogohlantiradi).
Paid content uchun bu halokatli — yakuniy ochiq URL nusxalanadi. **Paid content (PAY_PER_FILM/PREMIUM) faqat
backend-proxy yoki Telegram-MTProto manbalarда bo'lishi shart** — hech qachon public 302. Register/grant
chegarasida policy↔source_type mosligi majburiy tekshiriladi.

## Qaror

**ADR-014'ni un-defer qilish — credential-free core'ni HOZIR qurish, quyidagi xavfsizlik constraint'lari bilan:**

**Build order (ADR-014 tasdiqlangan) + kengash kuchaytmalari:**
1. **Viewer-bound ticket + play-vaqti proof** (xavfsizlik prerequisite): `sign_play` payload'iga telegram_id
   (gated/paid titullar uchun; FREE_PUBLIC legacy `id:exp` saqlanadi — stream-proxy signer buzilmaydi, two-way
   door). Play-vaqtida short-lived per-viewer credential (signed cookie/session, ≤1h freshness paid path uchun).
2. **`Transaction` + `EntitlementGrant` modellar + migration** (platform store, core'ga EMAS): Transaction =
   immutable ledger, `provider + provider_ref` UNIQUE (idempotency); EntitlementGrant = yagona gate-read manbai,
   `scope ∈ {film, premium}`, `expires_at` nullable (PPV=NULL perpetual, subscription=dated — bitta jadval).
3. **Grant logic** (`apply_paid_transaction`, idempotent — `promo.py:249-283` naqshi: atomic claim + IntegrityError
   swallow) + gate wiring (`PayPerFilmGate`/`PremiumGate` grant'ni JONLI o'qiydi, JWT flag EMAS — clawback/expiry
   uchun).
4. **Stars adapter logic** (unit-tested, credential-free): `answer_invoice(XTR, provider_token='')` →
   `pre_checkout_query` (server-side known-order tekshiruvi) → `successful_payment` → `Transaction` →
   `apply_paid_transaction`. Handler mantiqi sintetik payload bilan test qilinadi.

**Xavfsizlik constraint'lari (hard, kengash):**
- **(a)** viewer-bound ticket + **play-vaqti viewer-proof** (URL'dagi tid yolg'iz emas). Paid path freshness ≤1h.
- **(a′) VETO:** paid content faqat non-proxy manbalar; policy↔source_type moslik register/grant'da majburiy.
- **(b)** grant FAQAT server webhook/`successful_payment` yo'lida yoziladi — client "men to'ladim" endpoint YO'Q.
- **(c)** Stars trust: `successful_payment` autentifikatsiyalangan Bot API'dan; payload-over-amount (pre_checkout
  known-order + amount server-stored `Transaction.amount_minor`ga mos).
- **(d)** idempotency: UNIQUE(provider, provider_ref) + `apply_paid_transaction` INSERT-if-absent — webhook replay
  double-grant qilmaydi.
- **(e)** promo/referral hech qachon paid-tier bepul bermaydi (distinct scope; paid gate faqat haqiqiy paid grant
  o'qiydi). Referral anti-abuse checkout MVP'dan KEYIN (ADR-014 step 5).
- **Concurrency cap** (per-viewer active-stream) — subscription/Premium'dan OLDIN (account-sharing nazorati); PPV
  single-purchase uchun past xavf.

**Jonli Stars go-live** credential-gated (ishlaydigan aiogram bot + real Stars) — kod offline test qilinadi.

## Oqibatlar

**(+)** Monetizatsiya spine kod tayyor bo'ladi (credential-free); jonli Stars faqat bot+credential bilan ulanadi.
**(+)** Data model two-way door (2 additive jadval, `expires_at` nullable — PPV→subscription bir jadval).
Core payment-agnostic saqlanadi (ADR-003).
**(+)** Stars = merchant paperwork yo'q, mahalliy moliyaviy reg yo'q (Telegram-native), revenue test uchun eng tez.
**(−)** Stars ~30% ushlanma (mobil'da muqarrar) — Payme/Click (2-3%) keyingi bosqichda arzonroq qamrov.
**(−)** Ticket-signature o'zgarishi stream-proxy signer bilan lockstep (gated-only qilinadi — FREE_PUBLIC payload
tegilmaydi, two-way door).
**(−)** Play-vaqti viewer-proof (cookie/session) — `<video>` GET uchun qo'shimcha infra; ticket-binding'dan katta.
**(−)** Narx/free-limit modeli hali qurilmaydi — alohida PO sub-qaror (§18.4 config-driven).
**Veto (hard):** (1) client-trusted "men to'ladim" grant-write. (2) Transaction/EntitlementGrant core'da. (3)
`ViewerIdentity.is_premium` client'dan. (4) paid content proxy-redirect manbada. (5) naqd/withdrawable referral
(ADR-014 §16).
**Bog'liq:** ADR-014 (model), ADR-011 (gate), ADR-003 (core payment-agnostic). BUSINESS.md §18.7 build faollashdi.

## Go-live blokerlari (paid gate'larni un-stub qilishdan OLDIN — security review, SP1)

Bu ikkitasi credential-free core'da hal qilinmaydi (deploy/infra), lekin **real paid revenue'dan oldin SHART**:
1. **Play-vaqti viewer-proof (cookie/session).** SP1 viewer-bound ticket'ni (mint-binding + short TTL) berdi, lekin
   `<video>` split-origin (stream.bugvector.uz vs tezkino.bugvector.uz) bo'lgani uchun play-vaqti cookie hali yo'q.
   Ulashilgan bound URL TTL tugagunicha ishlaydi. Hozir **latent** (paid ticket mint qilinmaydi — gate deny-stub),
   lekin PAY_PER_FILM/PREMIUM un-stub bo'lishidan oldin yopilishi SHART. Kod: `public_stream.py` play_title izohi
   plug-point'ni belgilaydi.
2. **Legacy Node stream-proxy dekommissiya.** `stream-proxy/src/server.js` o'z `/v1/ticket` + `/v1/play`'iga ega —
   **gate-blind, VETO-blind, tid-blind** (faqat `id:exp` tekshiradi). Agar u live secret bilan ishga tushsa va
   gated/paid `tezkino_id` bilan kesishsa — barcha nazoratni chetlab o'tadi. Hozir compose'da yo'q (latent), lekin
   paid go-live'dan oldin dekommissiya yoki live secret'ni ulashmasligi tasdiqlanishi SHART.
