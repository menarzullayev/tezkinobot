import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Public cinema SPA (tezkino.bugvector.uz). Dev server proxies /api to the
// FastAPI backend so the SPA can call the public catalog endpoints locally.
export default defineConfig({
    plugins: [react()],
    server: {
        port: 3001,
        proxy: {
            '/api': {
                target: 'http://localhost:8000',
                changeOrigin: true,
            },
        },
    },
})
