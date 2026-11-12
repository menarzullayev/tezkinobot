import React from 'react'
import ReactDOM from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { initTelegramWebApp } from './lib/telegram'
import { applyAppearance } from './lib/appearance'
import { applyTheme } from './lib/theme'

// Reflect the saved (or default light) theme first, so the design tokens (--h-bg / --h-panel) are resolved…
// The chosen layout / skin go on <html> before first paint (data-layout / data-skin), so there is no flash of the wrong look.
applyAppearance()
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
