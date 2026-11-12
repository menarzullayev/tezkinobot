import type { SkinId } from '../lib/appearance'

/** `native` = the layout's own palette (no skin stylesheet). Every other skin is one lazily loaded CSS file. */
export interface SkinMeta {
    id: SkinId
    label: { uz: string; ru: string }
    blurb: { uz: string; ru: string }
    /** Picker swatch: page background, ink, accent (light mode). Keep in sync with the skin file. */
    swatch: { bg: string; ink: string; accent: string }
    /** Dynamic import of the skin stylesheet; `null` for `native`. */
    load: (() => Promise<unknown>) | null
}

export const SKINS: SkinMeta[] = [
    { id: 'native', label: { uz: 'Asl', ru: 'Родной' }, blurb: { uz: 'Joylashuvning o\'z ranglari', ru: 'Собственная палитра макета' }, swatch: { bg: '#f5f4ed', ink: '#141413', accent: '#c96442' }, load: null },
    { id: 'dashboard', label: { uz: 'Dashboard', ru: 'Дашборд' }, blurb: { uz: 'Yumshoq kartalar', ru: 'Мягкие карточки' }, swatch: { bg: '#f5f4ed', ink: '#141413', accent: '#c96442' }, load: () => import('./dashboard.css') },
    { id: 'swiss', label: { uz: 'Swiss', ru: 'Swiss' }, blurb: { uz: 'Chiziq va tipografika', ru: 'Линии и типографика' }, swatch: { bg: '#ffffff', ink: '#111111', accent: '#e30613' }, load: () => import('./swiss.css') },
    { id: 'flat', label: { uz: 'Flat', ru: 'Flat' }, blurb: { uz: 'Soyasiz, toza ranglar', ru: 'Без теней, чистые цвета' }, swatch: { bg: '#ecf0f1', ink: '#2c3e50', accent: '#3498db' }, load: () => import('./flat.css') },
    { id: 'material', label: { uz: 'Material', ru: 'Material' }, blurb: { uz: 'Balandlik va soyalar', ru: 'Высота и тени' }, swatch: { bg: '#fafafa', ink: '#212121', accent: '#6200ee' }, load: () => import('./material.css') },
    { id: 'editorial', label: { uz: 'Editorial', ru: 'Editorial' }, blurb: { uz: 'Serif, jurnal ko\'rinishi', ru: 'Антиква, журнальный вид' }, swatch: { bg: '#f7f3ea', ink: '#1a1a1a', accent: '#9b2c1f' }, load: () => import('./editorial.css') },
    { id: 'neobrutalism', label: { uz: 'Neo-brutalism', ru: 'Нео-брутализм' }, blurb: { uz: 'Qalin chegara, qattiq soya', ru: 'Толстая рамка, жёсткая тень' }, swatch: { bg: '#fff4d6', ink: '#000000', accent: '#ff5c8a' }, load: () => import('./neobrutalism.css') },
    { id: 'terminal', label: { uz: 'Terminal', ru: 'Терминал' }, blurb: { uz: 'Monospace, konsol', ru: 'Моноширинный, консоль' }, swatch: { bg: '#0b0f0b', ink: '#b6f2b6', accent: '#39ff14' }, load: () => import('./terminal.css') },
    { id: 'glass', label: { uz: 'Glassmorphism', ru: 'Glassmorphism' }, blurb: { uz: 'Shaffof, xiralashgan', ru: 'Прозрачное, матовое стекло' }, swatch: { bg: '#1b2440', ink: '#f4f7ff', accent: '#7aa2ff' }, load: () => import('./glass.css') },
    { id: 'neumorphism', label: { uz: 'Neumorphism', ru: 'Neumorphism' }, blurb: { uz: 'Yumshoq bo\'rtma', ru: 'Мягкий рельеф' }, swatch: { bg: '#e3e8ee', ink: '#1f2933', accent: '#3b6fd8' }, load: () => import('./neumorphism.css') },
    { id: 'clay', label: { uz: 'Claymorphism', ru: 'Claymorphism' }, blurb: { uz: 'Gil, hajmli', ru: 'Глина, объём' }, swatch: { bg: '#fdeedd', ink: '#3a2a22', accent: '#ff7a59' }, load: () => import('./clay.css') },
    { id: 'aurora', label: { uz: 'Aurora', ru: 'Аврора' }, blurb: { uz: 'Gradient fon', ru: 'Градиентный фон' }, swatch: { bg: '#0d1330', ink: '#eef2ff', accent: '#5eead4' }, load: () => import('./aurora.css') },
    { id: 'skeuomorphism', label: { uz: 'Skeuomorphism', ru: 'Скевоморфизм' }, blurb: { uz: 'Metall va relyef', ru: 'Металл и рельеф' }, swatch: { bg: '#cfd2d6', ink: '#1c1f23', accent: '#b8860b' }, load: () => import('./skeuomorphism.css') },
]
