import type { ComponentType } from 'react'
import type { LayoutId } from '../lib/appearance'

/**
 * Lazy loaders, one per layout. A layout package (`layouts/<id>/index.tsx`) default-exports ONE component that
 * renders the whole route tree for that layout (its own <Routes>, shell, pages) and imports its own scoped
 * stylesheet. Only the active layout's chunk is fetched. `App` mounts the result inside the router.
 */
export const LAYOUT_LOADERS: Record<LayoutId, () => Promise<{ default: ComponentType }>> = {
    classic: () => import('./classic'),
    afisha: () => import('./afisha'),
    kod: () => import('./kod'),
    arxiv: () => import('./arxiv'),
}

export interface LayoutMeta {
    id: LayoutId
    label: { uz: string; ru: string }
    blurb: { uz: string; ru: string }
}

export const LAYOUTS: LayoutMeta[] = [
    { id: 'classic', label: { uz: 'Klassik', ru: 'Классика' }, blurb: { uz: 'Iliq pergament, yumshoq kartalar', ru: 'Тёплый пергамент, мягкие карточки' } },
    { id: 'afisha', label: { uz: 'Afisha', ru: 'Афиша' }, blurb: { uz: 'Qorong\'u tuvalda poster zali', ru: 'Постерный зал на тёмном холсте' } },
    { id: 'kod', label: { uz: 'Kod', ru: 'Код' }, blurb: { uz: 'Chipta-kiosk: kod yoki nom kiriting', ru: 'Билетная касса: введите код или название' } },
    { id: 'arxiv', label: { uz: 'Arxiv', ru: 'Архив' }, blurb: { uz: 'Zich katalog, filtrlar chapda', ru: 'Плотный каталог, фильтры слева' } },
]
