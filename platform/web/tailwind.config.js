/** @type {import('tailwindcss').Config} */
export default {
    content: [
        "./index.html",
        "./src/**/*.{js,ts,jsx,tsx}",
    ],
    darkMode: 'class',
    theme: {
        extend: {
            fontFamily: {
                sans: ['Manrope', 'system-ui', 'sans-serif'],
                display: ['Syne', 'system-ui', 'sans-serif'],
            },
            colors: {
                primary: {
                    50: '#fbf7e8',
                    100: '#f5ecc6',
                    200: '#ebd98e',
                    300: '#dfc456',
                    400: '#d4b23e',
                    500: '#c9a227',
                    600: '#a88420',
                    700: '#87661a',
                    800: '#664e14',
                    900: '#45360e',
                    950: '#2a2108',
                },
                // Cinema blacks — warm-neutral, not slate/blue
                dark: {
                    50: '#f5f0e8',
                    100: '#e8e2d6',
                    200: '#cfc8b8',
                    300: '#a39e93',
                    400: '#7a766e',
                    500: '#5c5953',
                    600: '#3f3d3a',
                    700: '#2a2928',
                    800: '#1c1c1e',
                    850: '#18181a',
                    900: '#141416',
                    950: '#0a0a0b',
                }
            },
            animation: {
                'fade-in': 'fadeIn 0.2s ease-out',
                'slide-up': 'slideUp 0.3s ease-out',
                'slide-in-right': 'slideInRight 0.3s ease-out',
                'scale-in': 'scaleIn 0.2s ease-out',
                'pulse-subtle': 'pulseSubtle 2s ease-in-out infinite',
                'glow': 'glow 2s ease-in-out infinite',
                'shimmer': 'shimmer 2s linear infinite',
            },
            keyframes: {
                fadeIn: {
                    '0%': { opacity: '0' },
                    '100%': { opacity: '1' },
                },
                slideUp: {
                    '0%': { opacity: '0', transform: 'translateY(10px)' },
                    '100%': { opacity: '1', transform: 'translateY(0)' },
                },
                slideInRight: {
                    '0%': { opacity: '0', transform: 'translateX(20px)' },
                    '100%': { opacity: '1', transform: 'translateX(0)' },
                },
                scaleIn: {
                    '0%': { opacity: '0', transform: 'scale(0.95)' },
                    '100%': { opacity: '1', transform: 'scale(1)' },
                },
                pulseSubtle: {
                    '0%, 100%': { opacity: '1' },
                    '50%': { opacity: '0.8' },
                },
                glow: {
                    '0%, 100%': { boxShadow: '0 0 20px rgba(201, 162, 39, 0.25)' },
                    '50%': { boxShadow: '0 0 28px rgba(201, 162, 39, 0.4)' },
                },
                shimmer: {
                    '0%': { backgroundPosition: '-200% 0' },
                    '100%': { backgroundPosition: '200% 0' },
                },
            },
            backdropBlur: {
                xs: '2px',
            },
            boxShadow: {
                'glow': '0 0 20px rgba(201, 162, 39, 0.25)',
                'glow-lg': '0 0 36px rgba(201, 162, 39, 0.35)',
                'inner-glow': 'inset 0 0 20px rgba(201, 162, 39, 0.08)',
            },
        },
    },
    plugins: [],
}
