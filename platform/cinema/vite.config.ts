import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Public cinema SPA (tezkino.bugvector.uz). Dev server proxies /api (public catalog)
// and /v1 (ticket + HMAC Range stream) to the FastAPI backend so the SPA — and the
// Telegram Mini App it doubles as — can call both surfaces locally.
export default defineConfig({
    plugins: [react()],
    server: {
        port: 3001,
        proxy: {
            '/api': {
                target: 'http://localhost:8000',
                changeOrigin: true,
            },
            '/v1': {
                target: 'http://localhost:8000',
                changeOrigin: true,
            },
        },
    },
})
