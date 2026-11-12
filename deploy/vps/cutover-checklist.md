# B2 cutover checklist

## Oldindan
- [ ] VPS ochildi (Ubuntu 24.04, 2vCPU/4GB)
- [ ] SSH kalit ishlaydi (`ssh deploy@VPS`)
- [ ] `sudo bash bootstrap.sh` bajarildi
- [ ] GHCR’dan image tortish uchun `docker login ghcr.io` (GITHUB_TOKEN yoki PAT `read:packages`)
- [ ] `.env.prod` to‘ldirildi (`openssl rand -hex 32` JWT/STREAM uchun)
- [ ] Lokal `platform` DB dan dump olindi (agar ma’lumot ko‘chirish kerak)

## Ishga tushirish
- [ ] `docker compose -f docker-compose.prod.yml --env-file .env.prod up -d`
- [ ] `curl -fsS http://127.0.0.1:8000/livez` → ok
- [ ] `curl -fsS http://127.0.0.1:8000/readyz` → ready
- [ ] Bot polling: logda getUpdates conflict YO‘Q

## DNS / Tunnel
- [ ] cloudflared VPS da ishlaydi; `api.bugvector.uz` → `127.0.0.1:8000`
- [ ] **Eski PC** tunnel ingress’dan `api.bugvector.uz` olib tashlandi
- [ ] `curl -fsS https://api.bugvector.uz/livez` → ok
- [ ] `curl -fsS https://tezkino.bugvector.uz` → 200 (Pages)
- [ ] Cinema katalog API orqali yuklanadi (PC o‘chiq bo‘lsa ham)

## Eski PC
- [ ] `systemctl --user disable --now tezkino-backend`
- [ ] (ixtiyoriy) library VPS ga ko‘chirilmaguncha `tezkino-library` qolishi mumkin
- [ ] PC ni o‘chirib tekshirish: Pages + API hali ishlaydi

## CD
- [ ] GitHub vars: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PATH`
- [ ] GitHub secret: `DEPLOY_SSH_KEY`
- [ ] `git tag vX.Y.Z && git push origin vX.Y.Z` → GHCR + deploy job

## Backup
- [ ] `backup-postgres.sh` cron (03:00 UTC)
- [ ] Bir marta restore dry-run qilindi
