/**
 * API client + React Query hooks for the Tezkino cinema SPA.
 *
 * Two surfaces live here:
 *  - `/api/catalog` — READ-ONLY, PUBLIC, no auth headers. Mirrors the backend catalog
 *    DTOs. There is no thumbnail URL (`thumbnail_file_id` is an opaque Telegram id we
 *    never fetch); posters fall back to a generated placeholder.
 *  - `/v1/ticket` — the watch-boundary write. It gates entitlement and, when the SPA runs
 *    inside the Telegram Mini App, forwards the signed `X-Telegram-Init-Data` so the
 *    backend can identify a verified viewer (ADR-011). A plain browser sends no header.
 */
import axios, { AxiosError } from 'axios'
import { useInfiniteQuery, useMutation, useQuery } from '@tanstack/react-query'
import { getTelegramInitData } from './telegram'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type CatalogContentType = 'movie' | 'series' | 'cartoon'

export type CatalogSortBy = 'rating' | 'views_count' | 'created_at' | 'release_year'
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
    // Optional public poster URL. A parallel backend task is adding this; when present
    // the poster renders <img src={poster_url}> and the gradient tone becomes the fallback.
    poster_url?: string | null
    /** Rich crawl metadata (director, actors, screenshots, likes, …). */
    properties?: Record<string, unknown> | null
}

export interface CatalogEpisode {
    id: number
    series_content_id: number
    season_number: number
    episode_number: number
    title: string
    file_type: string
}

export interface CatalogMediaFile {
    id: number
    file_type: string
    file_size: number | null
    file_name: string | null
}

export interface CatalogDetail extends CatalogItem {
    episodes: CatalogEpisode[]
    media_files: CatalogMediaFile[]
    // Watch-boundary contract (parallel backend task). `is_watchable` gates the enabled
    // "Tomosha qilish" button; `watch_id` is the opaque id passed to POST /v1/ticket.
    // Optional here so the SPA stays type-safe and shows "Tez orada" until the field ships.
    is_watchable?: boolean
    watch_id?: string | null
    source_type?: string | null
    // ADR-013 Faza 1b: proxy quality labels (highest first, e.g. ["1080p","720p","480p"]) for the player's
    // quality selector. Absent/null → single-quality (the player shows no selector). Display metadata only.
    available_qualities?: string[] | null
    // ADR-024 #8: the canonical DIRECT reel code — shown as "Kod:" and used for the bot deep link. The
    // per-platform codes are for reels; this is the one the app surfaces. Null until backfilled.
    direct_code?: string | null
    /** Tezkino-native like count (separate from crawl properties.likes). */
    tezkino_likes?: number
    tezkino_dislikes?: number
    comments_count?: number
}

export type VoteValue = 'like' | 'dislike'

export interface Engagement {
    likes: number
    dislikes: number
    comments_count: number
    my_vote: VoteValue | null
}

export interface TitleComment {
    id: number
    body: string
    author_name: string
    created_at: string
    is_mine: boolean
}

export interface CommentPage {
    items: TitleComment[]
    limit: number
    offset: number
    has_more: boolean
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
    language?: string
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

// withCredentials: the browser Login Widget session is an httpOnly cookie (ADR-025), so it only
// travels if the request opts in. Safe cross-origin because the backend pins explicit origins with
// allow_credentials=True — a wildcard origin would make the browser refuse credentialed requests.
export const api = axios.create({ baseURL, withCredentials: true })

// The watch-boundary surface lives under /v1 (same origin; proxied to the backend by
// nginx in prod and vite in dev). Kept on its own instance so the catalog GETs stay
// header-free while ticket writes can attach the Telegram init-data header.
const v1 = axios.create({
    baseURL: `${import.meta.env.VITE_API_BASE_URL ?? ''}/v1`,
    withCredentials: true,
})

/** Reject SPA HTML / non-JSON bodies that slip through a misconfigured API base (Pages catch-all). */
api.interceptors.response.use((response) => {
    const data = response.data
    if (typeof data === 'string' && /^\s*<(!doctype|html)\b/i.test(data)) {
        return Promise.reject(
            new Error(
                `API returned HTML instead of JSON (${response.config.url ?? 'unknown'}) — check VITE_API_BASE_URL`,
            ),
        )
    }
    return response
})
v1.interceptors.response.use((response) => {
    const data = response.data
    if (typeof data === 'string' && /^\s*<(!doctype|html)\b/i.test(data)) {
        return Promise.reject(
            new Error(
                `API returned HTML instead of JSON (${response.config.url ?? 'unknown'}) — check VITE_API_BASE_URL`,
            ),
        )
    }
    return response
})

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
export function useCatalogBrowseInfinite(
    params: Omit<CatalogBrowseParams, 'offset' | 'limit'> = {},
    options: { enabled?: boolean } = {},
) {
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
        enabled: options.enabled ?? true,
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

// ---------------------------------------------------------------------------
// Complaint / takedown (POST /api/complaints)
// ---------------------------------------------------------------------------

/** Public complaint body. `reporter_ref` is the Telegram user id when trivially known; omit = anonymous. */
export interface ComplaintPayload {
    numeric_id: number
    reason: string
    reporter_ref?: number
}

/** Constant ack from the backend — deliberately reveals nothing about the film. */
export interface ComplaintAck {
    status: string
}

/**
 * Submit a copyright / abuse report against a title. Public, rate-limited, anonymous OK.
 * Goes through the catalog `api` instance (base `/api`) → POST /api/complaints.
 */
export function useSubmitComplaint() {
    return useMutation<ComplaintAck, AxiosError, ComplaintPayload>({
        mutationFn: async (payload) => {
            const { data } = await api.post<ComplaintAck>('/complaints', payload)
            return data
        },
    })
}

// ---------------------------------------------------------------------------
// Watch — ticket (POST /v1/ticket)
// ---------------------------------------------------------------------------

/** Gate outcomes the backend returns on a 403 (ADR-011 entitlement `required_action`). */
export type RequiredAction = 'login' | 'join_channel' | 'premium_required' | 'purchase_required'

export interface TicketResponse {
    playUrl: string
    expiresAt: number
    id: string
    title: string
    /** §18.5 (b): true when this is an ungated preview peek before the entitlement gate. */
    preview?: boolean
    /** Client should pause and show the gate after this many seconds of preview playback. */
    previewSeconds?: number
}

/**
 * A structured ticket failure so the UI can branch instead of showing a generic error:
 *  - status 403 → a gate; read `requiredAction` (may be null for a bare "forbidden")
 *  - status 404 → the title is not registered for streaming
 *  - status 429 → rate-limited (verify-spam) — "biroz kuting", retry after a short cooldown
 *  - status 0   → network / non-HTTP failure
 *
 * `channelUrl` carries the JOIN_CHANNEL deep-link the backend attaches to a `join_channel`
 * 403 (ADR-016) so the gate can render a "Kanalga qo'shil" button. Null for every other
 * outcome (and in dev before the backend ships the field).
 *
 * `botUrl` is the same idea for a LOGIN 403: a browser visitor has no Telegram `initData`, so a
 * viewer-bound title can never play there — retrying is futile. The link lets the gate send them
 * to the bot instead of leaving them at a dead end.
 */
/** One channel the viewer must join to pass the gate (ADR-023 #5/#10 — sold partner slots). */
export interface GateChannel {
    title: string
    url: string
}

export class TicketError extends Error {
    readonly status: number
    readonly code: string
    readonly requiredAction: RequiredAction | null
    readonly channelUrl: string | null
    readonly botUrl: string | null
    /**
     * Every channel this viewer must join, when the gate is backed by sold slots.
     *
     * `channelUrl` remains the SINGLE blocking channel (the one the check stopped on), so a client that
     * renders one button still converges — it just walks the list one join at a time. This array lets the
     * viewer clear all of them in one pass instead.
     */
    readonly channels: GateChannel[]

    constructor(
        status: number,
        code: string,
        requiredAction: RequiredAction | null,
        channelUrl: string | null = null,
        botUrl: string | null = null,
        channels: GateChannel[] = [],
    ) {
        super(code)
        this.name = 'TicketError'
        this.status = status
        this.code = code
        this.requiredAction = requiredAction
        this.channelUrl = channelUrl
        this.botUrl = botUrl
        this.channels = channels
    }
}

/** Normalize any thrown value into a TicketError, unwrapping FastAPI's `{ detail: {...} }`. */
function toTicketError(err: unknown): TicketError {
    if (err instanceof AxiosError && err.response) {
        // ADR-016: the JOIN_CHANNEL 403 detail carries `channel_url` alongside `required_action`.
        const detail = (
            err.response.data as {
                detail?: {
                    error?: string
                    required_action?: RequiredAction | null
                    channel_url?: string | null
                    bot_url?: string | null
                    channels?: GateChannel[] | null
                }
            }
        )?.detail
        return new TicketError(
            err.response.status,
            detail?.error ?? 'error',
            detail?.required_action ?? null,
            detail?.channel_url ?? null,
            detail?.bot_url ?? null,
            Array.isArray(detail?.channels) ? detail.channels.filter((c) => c?.url) : [],
        )
    }
    return new TicketError(0, 'network_error', null)
}

/**
 * Request a signed play ticket for a title. Inside the Telegram Mini App the raw,
 * HMAC-signed init-data is forwarded so the backend can identify a verified viewer;
 * in a plain browser no header is sent (anonymous — FREE_PUBLIC titles still play).
 * Rejects with a {@link TicketError} so callers can distinguish 403 gates from 404.
 */
/** How many times a ticket request is retried after a TRANSPORT failure (no HTTP response at all). */
const TICKET_TRANSPORT_RETRIES = 2

export function useCreateTicket() {
    return useMutation<TicketResponse, TicketError, { id: string; quality?: string; preview?: boolean }>({
        mutationFn: async ({ id, quality, preview }) => {
            const headers: Record<string, string> = {}
            const initData = getTelegramInitData()
            if (initData) headers['X-Telegram-Init-Data'] = initData
            // Retry ONLY when the request never got an answer. The Telegram in-app WebView reaches
            // Cloudflare over HTTP/3 and older clients drop the connection mid-request
            // (net::ERR_QUIC_PROTOCOL_ERROR); without a retry a single blip means the film simply
            // never opens. A response — including a 403 gate deny — is a real answer and is returned
            // as-is: re-sending a deny would be wrong and would hammer the entitlement check.
            for (let attempt = 0; ; attempt++) {
                try {
                    const { data } = await v1.post<TicketResponse>(
                        '/ticket',
                        { id, quality, preview: preview || undefined },
                        { headers },
                    )
                    return data
                } catch (err) {
                    const noResponse = err instanceof AxiosError && !err.response
                    if (!noResponse || attempt >= TICKET_TRANSPORT_RETRIES) throw toTicketError(err)
                    await new Promise((r) => setTimeout(r, 400 * (attempt + 1)))
                }
            }
        },
    })
}
