import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Minimal Node global declaration (the cinema project has no @types/node); keeps the config type-clean.
declare const process: { env: Record<string, string | undefined> }

// Public cinema SPA (tezkino.bugvector.uz). Dev server proxies /api (public catalog)
// and /v1 (ticket + HMAC Range stream) to the FastAPI backend so the SPA — and the
// Telegram Mini App it doubles as — can call both surfaces locally.
// Dev proxy target is configurable via VITE_PROXY_TARGET (default localhost:8000) so the SPA can
// point at a backend on any port during local testing without a code change.
const proxyTarget = process.env.VITE_PROXY_TARGET || 'http://localhost:8000'

export default defineConfig({
    plugins: [react()],
    server: {
        port: 3001,
        proxy: {
            '/api': { target: proxyTarget, changeOrigin: true },
            '/v1': { target: proxyTarget, changeOrigin: true },
        },
    },
})
