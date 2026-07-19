# Tezkino

O'zbek tilida tarjima kinoteatr — filmlar, seriallar, anime. Telegram bot + Mini App + web + TV.

**Monorepo.** Asosiy mahsulot — `platform/` (modulli monolit, umumiy `core/` domeni ustida, ADR-006).
Vizyon: [PRODUCT.md](PRODUCT.md) · Arxitektura: [ARCHITECTURE.md](ARCHITECTURE.md) ·
Biznes: [BUSINESS.md](BUSINESS.md) · Qoidalar: [CONSTITUTION.md](CONSTITUTION.md)

## Struktura
| Yo'l | Nima |
|---|---|
| `core/` | domen yadrosi (transport-mustaqil biznes-mantiq) |
| `platform/backend/` | FastAPI + aiogram bot + core — **asosiy backend** |
| `platform/cinema/` | public kinoteatr SPA / Telegram Mini App |
| `platform/web/` | kutubxona SPA + `/admin` panel |
| `src/` | eski vanilla-JS demo SPA (legacy — `platform/cinema` almashtiradi) |
| `stream-proxy/` | eski Node ticket proxy (legacy — dekomissiya kutilmoqda, ADR-018) |

## Ishga tushirish (to'liq stack)
```bash
cd platform
cp .env.example .env      # sirlarni to'ldiring — jadval: docs/DEPLOYMENT.md
docker compose build      # backend (context=repo root, core/ bilan) + web + cinema
docker compose up -d
curl localhost:8000/livez && curl localhost:8000/readyz
```

## Test / gate
```bash
python3 -m pytest core/tests -q                              # core
ruff check core/ && mypy core/ --config-file core/pyproject.toml
python3 -m pytest platform/backend/tests -q                   # platform
python3 scripts/validate_setup.py                             # setup validatori
```

## Legacy demo SPA (root Vite)
```bash
npm install && npm run dev        # http://localhost:5173 → #/watch/kalaxari-tuzogi
```
Marshrutlar: `#/` bosh sahifa · `#/watch/:id` player. Stream adapteri: `src/streamAdapter.js`
(AsilMedia CDN to'g'ridan-to'g'ri MP4) yoki signed ticket → PC proxy.

## Deploy
`vX.Y.Z` tag → GHCR image publish + gated SSH deploy. Runbook, env/secrets jadvali, migratsiyalar va
**go-live blokerlari**: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

> ⚠️ To'lovlar (PAY_PER_FILM/PREMIUM) qurilgan, lekin **daromad yoqilmagan** — 4 ta blocker ochiq (ADR-018).

## Repo
GitHub (private): `github.com/menarzullayev/tezkinobot` · yagona trunk: `main`.
