# ADR-012: Catalog ↔ Streaming reconciliation — how a browsable film becomes watchable

**Sana:** 2026-07-17 · **Holat:** Accepted (A1 tanlandi, 2026-07-17) · A2 keyingi sprint (Proposed)

> Module-completeness audit (2026-07-17) topilmasi: browsable **Catalog** (core store) va streamable
> **content** (PublicTitle, storage-channel) ikki **ajralgan** tizim — foydalanuvchi katalogdan film tomosha
> qila olmaydi. Bu ADR texnik yechim yo'nalishini belgilaydi (ADR-004 dual-store tension'ni konkretlashtiradi).

## Kontekst
- **Catalog** (core store, ADR-006/007/009): `MediaContent` + `MediaFile.telegram_file_id`, `numeric_id`.
  Browsable (cinema SPA to'liq ulangan). `seed_catalog.py` faqat **metadata** yaratadi — media-fayl/manba YO'Q.
- **Streamable** (platform store): `PublicTitle` (`tezkino_id` → `channel_message_id`) → `streaming.py`
  MTProto Range. Ishlaydi (1 title: merlin-65). Ticket + EntitlementService gate shu yo'lda (ADR-011).
- **Uzilish:** ikki ajralgan id-fazo (`numeric_id` int vs `tezkino_id` str), ko'prik yo'q, va katalog
  filmlarida stream-manba yo'q.

**Texnik konstrikt (tekshirilgan):** `streaming.py` faqat **storage-channel message** orqali oqadi
(`get_messages(chat_id, message_id)` → `stream_media(msg)`). core `MediaFile.telegram_file_id` — legacy
aiogram (Bot-API) file_id formatida; Bot-API file_id MTProto user-session'ning `stream_media`'siga **ko'chma
emas** (bot-scoped, boshqa encoding), va kodda uni oqadigan yo'l umuman yo'q. Demak katalog filmini
`telegram_file_id` orqali to'g'ridan oqib bo'lmaydi — manba **storage-channel message** bo'lishi shart.

## Qaror (tavsiya)
**1 — Streamable birlik = storage-channel message.** Yagona ishonchli mexanizm (`streaming.py`, isbotlangan).
Katalog film "watchable" bo'ladi FAQAT uning manbasi storage-channel'da (`channel_message_id`) bo'lsa.

**2 — Ko'prik (go-forward, ikki bosqich):**
- **Qisqa muddat (A1, buildable):** katalog film **publish** qilinganda uni PublicTitle sifatida ham
  ro'yxatga olish (`tezkino_id` = katalog kodi, `channel_message_id` = storage message). Cinema detail →
  `watch_id`/`is_watchable` (mavjud PublicTitle) → `/v1/ticket` (gate) → `/v1/play`. Gate + ticket allaqachon
  ishlaydi. Katalog DTO'siga `is_watchable`/`watch_id` qo'shiladi (reversible texnik maydon).
- **Uzoq muddat (A2, ADR-004 reconciliation):** yagona store — core `MediaFile`ga `channel_message_id`
  qo'shib, katalog-native ticket/play yo'li; alohida `PublicTitle` registri deprecatsiya. Bitta edit-yo'l
  ham browse ham watch'ni qamraydi.

**3 — Entitlement izchilligi:** gate PLAY chegarasida qoladi (ADR-011). A1'da PublicTitle'ning `access_policy`
katalog film'ga tegishli bo'ladi; A2'da policy core content'ga ko'chadi (baribir API-layerda hal qilinadi,
core payment-agnostic — ADR-003).

## A1 — qurilgan konvensiya (implemented 2026-07-17)

**Ko'prik konvensiyasi (aniq):** katalog film **watchable** — agar platform store'da shunday `PublicTitle`
mavjud bo'lsaki, uning `tezkino_id == content.custom_code` VA `channel_message_id IS NOT NULL` (ya'ni
storage-channel message bor → `/v1/ticket`+`/v1/play` orqali oqiladi). Bunda `watch_id = tezkino_id`.
`custom_code` None bo'lsa → hech qachon watchable (ko'prik idsi yo'q). `channel_message_id` NULL bo'lgan
qator (metadata-only / file_id-only seed) oqilmaydi → watchable emas.

**Qatlamlar (platform-only, core toza):**
- Query: `app/public_titles.py::get_watchable_public_title(db, tezkino_id)` — `channel_message_id IS NOT NULL`
  filtri bilan (API DB'ga to'g'ridan tegmaydi — CONSTITUTION Qoida 3).
- Response: `app/routers/catalog.py::CatalogDetail(MediaContentDetail)` — `is_watchable: bool`,
  `watch_id: Optional[str]`. Core `MediaContentDetail` schema'siga TEGILMADI (core streaming-agnostic, ADR-003).
- Endpoint: `GET /catalog/{id}` va `GET /catalog/code/{numeric_id}` — bitta platform-store lookup (bitta detail
  chaqiruvi, N+1 yo'q). Browse/list javoblari o'zgarmadi (watchability faqat detail sahifada hal qilinadi).
- Ticket yo'li o'zgarmadi: `POST /v1/ticket {id: <watch_id>}` allaqachon `get_public_title`'ni `tezkino_id`
  bo'yicha yechadi (ADR-011 gate PLAY chegarasida). HMAC/`/v1/play` tegilmadi.

**Chegaralanган (A1 dan tashqarida):** QAYSI filmlar content oladi — data-ops/ingest qarori (storage-channel
upload / AsilMedia WIP). Ko'prik mexanizmi tayyor; real E2E watch content kelganda ishlaydi.

## Oqibatlar
**(+)** Isbotlangan stream mexanizmi ustiga quriladi (yangi fragile file_id yo'li yo'q); gate/ticket qayta
ishlatiladi; A1 kichik + reversible; A2 dual-store tension'ni yopadi.

**(−) Bloklovchi bog'liqlik — CONTENT INGEST:** film storage-channel'ga **kirishi** kerak (`channel_message_id`).
Bu **AsilMedia crawler WIP** (`scripts/crawl_asilmedia.py` — pre-existing, tegilmaydi) yoki qo'lda/bot upload.
**E2E watch shu ingest'ga tayanadi** — ko'prik mexanizmi (A1) qurilsa ham, real video bo'lmaguncha tomosha
tekshirib bo'lmaydi. Ingest strategiyasi qisman PO/data qarori (qaysi manba, litsenziya).

**(−)** `telegram_file_id` portability farazi runtime'da (jonli Telegram + real file_id) tasdiqlanishi kerak —
lekin xavfsiz taraf: storage-channel yo'li baribir kerak, shuning uchun qaror shunga tayanadi.

## Keyingi qadam
1. **Buildable hozir:** A1 ko'prik mexanizmi — publish→PublicTitle register + katalog DTO `is_watchable`/`watch_id`
   + cinema watch tugmasi → `/v1/ticket` → `<video>` player + `/v1` proxy (nginx+vite). (E2E watch content
   kelganda ishlaydi.)
2. **Bloklangan:** real content ingest (AsilMedia WIP / storage-channel upload) — PO/data.
3. Qaror `Accepted`ga o'tsa (yo'nalish tasdiqlansa), A1 qurilib, A2 keyingi sprint'da rejalashtiriladi.
