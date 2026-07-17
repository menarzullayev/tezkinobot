/**
 * Public catalog API client + React Query hooks for the Tezkino cinema SPA.
 *
 * This surface is READ-ONLY and PUBLIC: no auth headers, no writes. It mirrors
 * the backend /api/catalog DTOs. Note there is no thumbnail URL — `thumbnail_file_id`
 * is an opaque Telegram id we never fetch; posters fall back to a generated placeholder.
 */
import axios, { AxiosError } from 'axios'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type CatalogContentType = 'movie' | 'series' | 'cartoon'

export type CatalogSortBy = 'rating' | 'views_count' | 'created_at'
export type SortOrder = 'asc' | 'desc'

export interface CatalogItem {
    id: number
    content_type: CatalogContentType
    numeric_id: number
    custom_code: string | null
    title: string
    description: string | null
    file_type: string | null
    rating: number | null
    views_count: number
    genre: string | null
    release_year: number | null
    country: string | null
    thumbnail_file_id: string | null
    language: string
    is_published: boolean
}

export interface CatalogEpisode {
    id: number
    series_content_id: number
    season_number: number
    episode_number: number
    title: string
    telegram_file_id: string
    file_type: string
}

export interface CatalogMediaFile {
    id: number
    telegram_file_id: string
    file_type: string
    file_size: number | null
    file_name: string | null
}

export interface CatalogDetail extends CatalogItem {
    episodes: CatalogEpisode[]
    media_files: CatalogMediaFile[]
}

export interface CatalogPage {
    items: CatalogItem[]
    limit: number
    offset: number
    has_more: boolean
}

export interface CatalogBrowseParams {
    content_type?: CatalogContentType
    genre?: string
    release_year?: number
    country?: string
    min_rating?: number
    sort_by?: CatalogSortBy
    sort_order?: SortOrder
    limit?: number
    offset?: number
}

export interface CatalogSearchParams {
    content_type?: CatalogContentType
    limit?: number
    offset?: number
}

// ---------------------------------------------------------------------------
// Client
// ---------------------------------------------------------------------------

// Relative /api by default (works behind the nginx / vite proxy). An absolute
// base can be supplied via VITE_API_BASE_URL for split-origin deployments.
const baseURL = `${import.meta.env.VITE_API_BASE_URL ?? ''}/api`

export const api = axios.create({ baseURL })

/** Build query params, dropping undefined / empty values. */
function toParams(input: Record<string, string | number | undefined>): Record<string, string | number> {
    const out: Record<string, string | number> = {}
    for (const [key, value] of Object.entries(input)) {
        if (value !== undefined && value !== '') out[key] = value
    }
    return out
}

/** True when an axios error is a 404 (used to render "not found" states). */
export function isNotFound(error: unknown): boolean {
    return error instanceof AxiosError && error.response?.status === 404
}

// ---------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------

export const CATALOG_PAGE_SIZE = 24

/** Compute the next `offset` for a page, or undefined when exhausted. */
function nextOffset(lastPage: CatalogPage): number | undefined {
    return lastPage.has_more ? lastPage.offset + lastPage.limit : undefined
}

/** Paginated browse with "Load more" (accumulates pages). */
export function useCatalogBrowseInfinite(params: Omit<CatalogBrowseParams, 'offset' | 'limit'> = {}) {
    return useInfiniteQuery<CatalogPage>({
        queryKey: ['catalog', 'browse-infinite', params],
        initialPageParam: 0,
        queryFn: async ({ pageParam }) => {
            const { data } = await api.get<CatalogPage>('/catalog', {
                params: toParams({ ...params, limit: CATALOG_PAGE_SIZE, offset: pageParam as number }),
            })
            return data
        },
        getNextPageParam: nextOffset,
        staleTime: 30_000,
    })
}

/** Paginated search with "Load more". Disabled until `q` is non-empty. */
export function useCatalogSearchInfinite(q: string, params: Pick<CatalogSearchParams, 'content_type'> = {}) {
    const query = q.trim()
    return useInfiniteQuery<CatalogPage>({
        queryKey: ['catalog', 'search-infinite', query, params],
        initialPageParam: 0,
        queryFn: async ({ pageParam }) => {
            const { data } = await api.get<CatalogPage>('/catalog/search', {
                params: toParams({ q: query, ...params, limit: CATALOG_PAGE_SIZE, offset: pageParam as number }),
            })
            return data
        },
        getNextPageParam: nextOffset,
        enabled: query.length > 0,
        staleTime: 30_000,
    })
}

export function useCatalogItem(contentId: number) {
    return useQuery<CatalogDetail>({
        queryKey: ['catalog', 'item', contentId],
        queryFn: async () => {
            const { data } = await api.get<CatalogDetail>(`/catalog/${contentId}`)
            return data
        },
        enabled: Number.isFinite(contentId) && contentId > 0,
        retry: false,
    })
}

export function useCatalogByCode(numericId: number) {
    return useQuery<CatalogDetail>({
        queryKey: ['catalog', 'code', numericId],
        queryFn: async () => {
            const { data } = await api.get<CatalogDetail>(`/catalog/code/${numericId}`)
            return data
        },
        enabled: Number.isFinite(numericId) && numericId > 0,
        retry: false,
    })
}

export function useRandomCatalog(enabled = true) {
    return useQuery<CatalogItem>({
        queryKey: ['catalog', 'random'],
        queryFn: async () => {
            const { data } = await api.get<CatalogItem>('/catalog/random')
            return data
        },
        enabled,
        // The featured pick is stable for the session so the hero doesn't flicker.
        staleTime: Infinity,
        retry: false,
    })
}
