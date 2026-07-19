/**
 * Admin API client + hooks (ADMIN_TOKEN bearer).
 *
 * SEPARATE from the main `api` instance in ./api.ts: the main client injects the USER JWT
 * (localStorage), while admin routes are gated by a single-operator ADMIN_TOKEN (ADR-008).
 * The token lives in sessionStorage (NOT localStorage) to reduce persistence of this powerful
 * secret — it is cleared when the tab closes. It is only ever sent to /api/admin/* routes.
 */
import axios, { AxiosError } from 'axios';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { API_ORIGIN } from './api';

export const ADMIN_TOKEN_KEY = 'tezkino_admin_token';

export const getAdminToken = (): string | null => sessionStorage.getItem(ADMIN_TOKEN_KEY);
export const setAdminToken = (token: string): void => sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
export const clearAdminToken = (): void => sessionStorage.removeItem(ADMIN_TOKEN_KEY);

// Same base as the main client. Split-origin aware: absolute (`${API_ORIGIN}/api`) when
// VITE_API_BASE_URL is set for static Pages, else relative '/api' for the Nginx reverse proxy.
export const adminApi = axios.create({ baseURL: `${API_ORIGIN}/api` });

// Inject the ADMIN_TOKEN unless the caller already set an explicit Authorization header
// (the login probe passes one directly, before the token is committed to sessionStorage).
adminApi.interceptors.request.use((config) => {
    const token = getAdminToken();
    if (token && !config.headers.Authorization) {
        config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
});

// The gate registers a handler here so a mid-session token rejection (401/403) bounces
// the operator back to the token-entry screen instead of showing a raw error.
let onAuthError: (() => void) | null = null;
export const setAdminAuthErrorHandler = (fn: (() => void) | null): void => {
    onAuthError = fn;
};

adminApi.interceptors.response.use(
    (response) => response,
    (error: AxiosError) => {
        const status = error.response?.status;
        if (status === 401 || status === 403) {
            onAuthError?.();
        }
        return Promise.reject(error);
    }
);

/** Turn an axios error into a human message — handles FastAPI 422 validation arrays and string details. */
export const adminErrorMessage = (err: unknown): string => {
    const e = err as AxiosError<{ detail?: unknown }>;
    const detail = e.response?.data?.detail;
    if (Array.isArray(detail)) {
        return detail
            .map((d: any) => {
                const loc = Array.isArray(d?.loc) ? d.loc.filter((x: unknown) => x !== 'body').join('.') : '';
                return loc ? `${loc}: ${d?.msg}` : d?.msg;
            })
            .join('; ');
    }
    if (typeof detail === 'string') return detail;
    if (e.response?.status) return `Request failed (${e.response.status})`;
    return e.message || 'Unknown error';
};

export const isAuthError = (err: unknown): boolean => {
    const status = (err as AxiosError)?.response?.status;
    return status === 401 || status === 403;
};

/**
 * Validate a candidate token against a real admin endpoint. Passes the header explicitly
 * so it works before the token is committed. Resolves on 2xx, rejects otherwise.
 */
export const probeAdminToken = async (token: string): Promise<void> => {
    await adminApi.get('/admin/catalog', {
        params: { limit: 1, offset: 0 },
        headers: { Authorization: `Bearer ${token}` },
    });
};

// ============================== Types ==============================

export type AdminContentType = 'movie' | 'series' | 'cartoon';

/** Mirrors core MediaContentRead (admin view includes unpublished drafts). */
export interface AdminCatalogItem {
    id: number;
    content_type: string;
    numeric_id: number;
    custom_code: string | null;
    title: string;
    description: string | null;
    file_type: string | null;
    rating: number | null;
    views_count: number;
    genre: string | null;
    release_year: number | null;
    country: string | null;
    thumbnail_file_id: string | null;
    language: string;
    is_published: boolean;
}

/** Mirrors core MediaContentCreate. */
export interface AdminCatalogCreate {
    content_type: AdminContentType;
    numeric_id: number;
    title: string;
    custom_code?: string | null;
    description?: string | null;
    rating?: number | null;
    genre?: string | null;
    release_year?: number | null;
    country?: string | null;
    thumbnail_file_id?: string | null;
    language?: string;
    is_published?: boolean;
    season_count?: number | null;
    episode_count?: number | null;
    is_animated_series?: boolean | null;
}

/** Mirrors core MediaContentUpdate (all optional; content_type/numeric_id are immutable). */
export type AdminCatalogUpdate = Partial<Omit<AdminCatalogCreate, 'content_type' | 'numeric_id'>>;

/** Mirrors PromoCodeListItem. */
export interface AdminPromoItem {
    id: number;
    code: string;
    content_id: number | null;
    campaign: string | null;
    source: string | null;
    max_uses: number | null;
    uses_count: number;
    expires_at: string | null;
    is_active: boolean;
    created_at: string;
    redemption_count: number;
}

export interface AdminPromoCreate {
    code: string;
    content_id?: number | null;
    campaign?: string | null;
    source?: string | null;
    max_uses?: number | null;
    expires_at?: string | null;
    is_active?: boolean;
}

export interface AdminPromoRedemption {
    user_ref: number;
    content_id: number | null;
    redeemed_at: string;
}

export interface AdminPromoDetail extends Omit<AdminPromoItem, 'redemption_count'> {
    redemption_count: number;
    redemptions: AdminPromoRedemption[];
}

// ============================== Catalog hooks ==============================

const CATALOG_KEY = ['admin', 'catalog'] as const;

export const useAdminCatalog = (limit = 200, offset = 0) => {
    return useQuery({
        queryKey: [...CATALOG_KEY, limit, offset],
        queryFn: async () => {
            const { data } = await adminApi.get<AdminCatalogItem[]>('/admin/catalog', {
                params: { limit, offset },
            });
            return data;
        },
        retry: false,
    });
};

export const useCreateCatalog = () => {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async (payload: AdminCatalogCreate) => {
            const { data } = await adminApi.post<AdminCatalogItem>('/admin/catalog', payload);
            return data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: CATALOG_KEY }),
    });
};

export const useUpdateCatalog = () => {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async ({ id, patch }: { id: number; patch: AdminCatalogUpdate }) => {
            const { data } = await adminApi.patch<AdminCatalogItem>(`/admin/catalog/${id}`, patch);
            return data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: CATALOG_KEY }),
    });
};

export const useSetPublished = () => {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async ({ id, published }: { id: number; published: boolean }) => {
            // `published` is a query param on this endpoint, not a body field.
            const { data } = await adminApi.post<AdminCatalogItem>(
                `/admin/catalog/${id}/publish`,
                null,
                { params: { published } }
            );
            return data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: CATALOG_KEY }),
    });
};

export const useDeleteCatalog = () => {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async (id: number) => {
            await adminApi.delete(`/admin/catalog/${id}`);
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: CATALOG_KEY }),
    });
};

// ============================== Promo hooks ==============================

const PROMO_KEY = ['admin', 'promo'] as const;

export interface AdminPromoListParams {
    active_only?: boolean;
    campaign?: string;
    limit?: number;
    offset?: number;
}

export const useAdminPromos = (params: AdminPromoListParams = {}) => {
    return useQuery({
        queryKey: [...PROMO_KEY, params],
        queryFn: async () => {
            const query: Record<string, unknown> = {
                active_only: params.active_only ?? false,
                limit: params.limit ?? 200,
                offset: params.offset ?? 0,
            };
            if (params.campaign) query.campaign = params.campaign;
            const { data } = await adminApi.get<AdminPromoItem[]>('/admin/promo', { params: query });
            return data;
        },
        retry: false,
    });
};

export const useCreatePromo = () => {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async (payload: AdminPromoCreate) => {
            const { data } = await adminApi.post<AdminPromoItem>('/admin/promo', payload);
            return data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: PROMO_KEY }),
    });
};

export const useTogglePromo = () => {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async ({ code, is_active }: { code: string; is_active: boolean }) => {
            const { data } = await adminApi.patch<AdminPromoItem>(
                `/admin/promo/${encodeURIComponent(code)}`,
                { is_active }
            );
            return data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: PROMO_KEY }),
    });
};

export const usePromoDetail = (code: string | null) => {
    return useQuery({
        queryKey: [...PROMO_KEY, 'detail', code],
        queryFn: async () => {
            const { data } = await adminApi.get<AdminPromoDetail>(
                `/admin/promo/${encodeURIComponent(code as string)}`,
                { params: { limit: 100, offset: 0 } }
            );
            return data;
        },
        enabled: !!code,
        retry: false,
    });
};

// ============================== Complaints ==============================

/** Complaint lifecycle: open -> dismissed | actioned. */
export type ComplaintStatus = 'open' | 'dismissed' | 'actioned';
/** Admin disposition: hide unpublishes the film, delete removes it, dismiss closes with no content change. */
export type ComplaintAction = 'hide' | 'delete' | 'dismiss';

/** Mirrors ComplaintRead (the action response). */
export interface AdminComplaint {
    id: number;
    numeric_id: number;
    reason: string;
    reporter_ref: number | null;
    status: string;
    action_taken: string | null;
    created_at: string;
    reviewed_at: string | null;
}

/** Mirrors ComplaintListItem — a complaint plus how many complaints target the same film. */
export interface AdminComplaintItem extends AdminComplaint {
    film_complaint_count: number;
}

const COMPLAINTS_KEY = ['admin', 'complaints'] as const;

export interface AdminComplaintListParams {
    status?: ComplaintStatus;
    limit?: number;
    offset?: number;
}

export const useAdminComplaints = (params: AdminComplaintListParams = {}) => {
    return useQuery({
        queryKey: [...COMPLAINTS_KEY, params],
        queryFn: async () => {
            const query: Record<string, unknown> = {
                limit: params.limit ?? 50,
                offset: params.offset ?? 0,
            };
            if (params.status) query.status = params.status;
            const { data } = await adminApi.get<AdminComplaintItem[]>('/admin/complaints', { params: query });
            return data;
        },
        retry: false,
    });
};

export const useActionComplaint = () => {
    const qc = useQueryClient();
    return useMutation({
        mutationFn: async ({ id, action }: { id: number; action: ComplaintAction }) => {
            const { data } = await adminApi.post<AdminComplaint>(`/admin/complaints/${id}/action`, { action });
            return data;
        },
        onSuccess: () => qc.invalidateQueries({ queryKey: COMPLAINTS_KEY }),
    });
};
