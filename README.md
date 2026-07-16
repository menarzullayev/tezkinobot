# Tezkino

Qorong‘u kinoteatr: katalog, qidiruv, player. AsilMedia hamkorligida birinchi real film — **Kalaxari tuzog‘i** (480p/720p/1080p).

## Ishga tushirish

```bash
cd /home/nsn/Telegram/tezkinobot
npm install
npm run dev
```

Brauzer: `http://localhost:5173` → `#/watch/kalaxari-tuzogi`

## Prod (sinov)

- https://tezkino.bugvector.uz
- https://tezkino.pages.dev

```bash
npm run build
npx wrangler pages deploy dist --project-name=tezkino
```

### Netlify (alt host)

`netlify.toml` — Vite build + SPA rewrite. Birinchi marta: `npx netlify login` → `npx netlify init`.

```bash
npm run build
npx netlify deploy --prod --dir=dist
```

## Routes

- `#/` — bosh sahifa
- `#/watch/:id` — player

## Stream

- AsilMedia CDN: `src/streamAdapter.js` (to‘g‘ridan-to‘g‘ri MP4)
- Telegram Storage: signed ticket → `https://stream.bugvector.uz` (PC proxy)

Test film: `#/watch/merlin-65` (Tezkino Storage).

Proxy: [`stream-proxy/README.md`](stream-proxy/README.md)

Library / bot / TV platform (imported TelePlay): [`platform/`](platform/)
