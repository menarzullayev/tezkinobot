# Tezkino Architecture

> Jonli hujjat — joriy tizim holatini aks ettiradi. Qarorlar: `docs/adr/`. Kelajak g'oyalar: `docs/rfc/`.

## Overview
Monorepo: bitta `core/` (domen), ko'p transport (`api/`, `bot/`, `webapp/`, `miniapp/`, `stream-proxy/`).

## Context
Manba: AsilMedia katalogi + Telegram Storage. Foydalanuvchi: o'zbek tomoshabin (web + Telegram).

## Modules
| Modul | Mas'uliyat | Holat |
|---|---|---|
| core/ | models · queries · schemas · config (aiogram-mustaqil) | Sprint 1'da legacy'dan ajratiladi |
| api/ | FastAPI REST | strangler (platform/ → api/) |
| bot/ | aiogram dispatcher | legacy'dan |
| webapp/ | Vite SPA | mavjud (`src/`) |
| miniapp/ | Telegram WebApp | rejalashtirilgan |
| stream-proxy/ | signed-ticket Range | mavjud |
| platform/ | mavjud FastAPI | strangler — Faza 3'da yo'qoladi |

## Sequence
(Sprint 1+ da to'ldiriladi: content-read, watch-ticket oqimlari.)

## Data Flow
(Sprint 1+ da mermaid bilan to'ldiriladi.)

## Deployment
Cloudflare Pages (webapp) + PC Docker/CF Tunnel (api/stream-proxy). Batafsil: DevOps agent.

## Decision Index
- ADR-001 — core/ ajratilishi (aiogram-mustaqil domen).
