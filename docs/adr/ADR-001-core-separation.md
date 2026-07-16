# ADR-001: core/ domenni transport'dan ajratish

**Sana:** 2026-07-16 · **Holat:** Accepted

## Kontekst
Legacy `tezkino-legacy` da model+query+schema qatlami aiogram'dan mustaqil — bu eng katta kuchi. Yangi tizim web+bot+miniapp uch transportga ega bo'ladi.

## Qaror
Domen mantiqi (SQLAlchemy models, query funksiyalari, Pydantic schemas, config) `core/` ichida yashaydi va **hech qanday transport (aiogram/FastAPI) importiga bog'liq bo'lmaydi**. `api/`, `bot/`, `miniapp/` bir xil `core/` ni chaqiradi.

## Oqibatlar
- (+) Kod takrori yo'q; test oson; transport almashtirsa bo'ladi.
- (+) CONSTITUTION Qoida 1'ni majburlaydi.
- (−) core/ import-tozaligini tekshiruvchi test kerak (Sprint 1: aiogram'siz core/ yuklanadi).
