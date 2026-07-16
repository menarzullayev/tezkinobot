# ADR-008: Core admin write layer (content management as a core domain operation)

**Sana:** 2026-07-17 · **Holat:** Accepted · **Manba:** Admin Panel moduli (ADR-006) · **Tuzatadi:** ADR-003 D2 ("admin CRUD core'dan TASHQARI")

## Kontekst
ADR-003 core'ni **content-serving** (find/watch) deb chekladi va "admin CRUD OUT" dedi — Sprint 1.8 minimal
qamrovi uchun. Endi ADR-006 bo'yicha **Admin Panel moduli** kerak: katalog kontentini yaratish/tahrirlash/nashr
etish. Savol — yozuv mantiqi qayerda yashaydi?

- **Router'da (platform)** — ADR-006'ni buzadi (biznes-mantiq/domen manipulyatsiyasi delivery qatlamida) + core
  sxemasiga bevosita bog'lanadi.
- **core query qatlamida** — ADR-006 bilan izchil (modullar core query'sini chaqiradi; domen core'da). ADR-003 D2'ni
  evolyutsiya qiladi.

## Qaror
Kontent boshqaruvi — **core domen operatsiyasi**. Yangi **`core/db/queries/admin_queries.py`** yozuv qatlami:
`create_content` (movie/series/cartoon), `update_content`, `set_published`, `delete_content`. Admin Panel moduli
(platform) — bu qatlam ustidan **ozg'in delivery** (RBAC + HTTP), biznes-mantiqsiz.

ADR-003 D2 yangilanadi: **entitlement/payment hali ham API-layer/core-dan tashqari**, LEKIN **kontent-boshqaruv
(admin write) core'da** (u domen operatsiyasi, to'lov emas). Read (find/watch) default **published-only**
(ADR-007 security fix); admin write + `include_unpublished` bilan draft'larni ko'radi/boshqaradi.

## Oqibatlar
- (+) ADR-006 boundary saqlangan: platform Admin moduli core query'sini chaqiradi, domen core'da.
- (+) Katalog to'ldiriladigan bo'ladi (Catalog moduli endi bo'sh emas).
- (+) Read/write bir domen modeli (core) — drift yo'q.
- (−) core endi yozuv operatsiyalariga ega (avval read-only edi) — lekin audit-decoupled, transport-mustaqil qoladi.
- Admin RBAC platformada (`admin_token`, constant-time) — core auth'ni bilmaydi (ADR-001/003 D2).
