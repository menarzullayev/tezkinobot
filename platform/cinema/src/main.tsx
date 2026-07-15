import React from 'react'
import ReactDOM from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter } from 'react-router-dom'
// Self-hosted fonts (no CDN — required for the CSP / offline Mini App).
import '@fontsource/manrope/400.css'
import '@fontsource/manrope/500.css'
import '@fontsource/manrope/600.css'
import '@fontsource/manrope/700.css'
import '@fontsource/newsreader/400.css'
import '@fontsource/newsreader/500.css'
import '@fontsource/newsreader/600.css'
import App from './App'
import { initTelegramWebApp } from './lib/telegram'
import { applyTheme } from './lib/theme'
import './styles.css'

// Reflect the saved (or default light) theme first, so the design tokens (--h-bg / --h-panel) are resolved…
applyTheme()

// …then signal readiness, expand, and blend the Telegram chrome with those tokens. No-op in a plain browser,
// so the standalone web experience is unchanged.
initTelegramWebApp()

const queryClient = new QueryClient({
    defaultOptions: {
        queries: {
            staleTime: 1000 * 60 * 5, // 5 minutes
            retry: 1,
            refetchOnWindowFocus: false,
        },
    },
})

ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
        <QueryClientProvider client={queryClient}>
            <BrowserRouter>
                <App />
            </BrowserRouter>
        </QueryClientProvider>
    </React.StrictMode>,
)
