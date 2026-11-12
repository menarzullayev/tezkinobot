# Tezkino B2 — VPS production (bitta PC bog‘liqligi yo‘q)

**Maqsad:** `api.bugvector.uz` (va kerak bo‘lsa `library`) **24/7 VPS**da ishlasin.
`tezkino.bugvector.uz` allaqachon Cloudflare Pages’da — PC o‘chsa ham SPA o‘lmaydi.
Muammo faqat **API + bot + DB** shu PC’da ekanligi.

```text
[Foydalanuvchi]
    │
    ├─ tezkino.bugvector.uz  → Cloudflare Pages (cinema)     ✅ PC’siz
    │
    └─ api.bugvector.uz      → Cloudflare Tunnel / DNS
                                → VPS :8000 (FastAPI+bot+Postgres)  ← B2
```

## Nima uchun Railway/Fly “free” emas

Telegram bot **polling** + MTProto session **doimiy jarayon** talab qiladi.
Sleep/spin-down qiladigan platformalar botni o‘ldiradi. **Doimiy VPS** (Hetzner/DO/…) — to‘g‘ri tanlov.

## Minimal VPS

| | Tavsiya |
|---|---|
| CPU / RAM | 2 vCPU · 4 GB RAM |
| Disk | 40 GB SSD |
| OS | Ubuntu 24.04 LTS |
| Soft | Docker Engine + Compose plugin |
| Oyiga | ~€4–6 (Hetzner CX22 / shunga o‘xshash) |

## Cutover qadamlari (operator)

1. VPS oching, SSH kalit qo‘ying, Docker o‘rnating (`deploy/vps/bootstrap.sh`).
2. Shu repodagi `deploy/vps/` ni VPS ga nusxalang yoki GHCR pull qiling.
3. `.env.prod` ni to‘ldiring (`env.prod.example` dan) — **sirlar VPS da qoladi**.
4. `docker compose -f docker-compose.prod.yml up -d`.
5. `curl https://<VPS-IP>:8000/livez` (yoki tunnel orqali) → `ok`.
6. Cloudflare Tunnel’ni **shu VPS**ga ko‘chiring **yoki** `api.bugvector.uz` A/AAAA ni VPS ga ulang.
7. Eski PC’dagi `tezkino-backend.service` ni `disable` qiling (ikki bot = getUpdates conflict).
8. GitHub: `DEPLOY_HOST` / `DEPLOY_USER` / `DEPLOY_PATH` + `DEPLOY_SSH_KEY` — tag push → avto-deploy.

## Fayllar

| Fayl | Vazifa |
|---|---|
| `docker-compose.prod.yml` | faqat `db` + `backend` (cinema Pages’da) |
| `env.prod.example` | majburiy env shabloni |
| `bootstrap.sh` | Ubuntu’da Docker + linger |
| `cloudflared-config.example.yml` | tunnel ingress namunasi |
| `backup-postgres.sh` | kunlik dump |
| `cutover-checklist.md` | bosqichma-bosqich belgilash |

## Agent cheklovi

Agent **VPS ocholmaydi** va sirlaringizni o‘zi saqlamaydi. Siz IP + SSH (yoki `DEPLOY_*`) bersangiz — cutover’ni shu yerdan bajarish mumkin.
