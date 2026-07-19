/**
 * API client and hooks for Tezkino platform backend.
 */
import axios from 'axios';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';

// Types
export interface User {
    id: number;
    telegram_id: number;
    username: string | null;
    first_name: string | null;
    last_name: string | null;
    created_at: string;
    last_active: string;
}

export interface Folder {
    id: number;
    name: string;
    parent_id: number | null;
    user_id: number;
    created_at: string;
    updated_at: string;
    file_count: number;
    children?: Folder[];
}

export interface TelegramFile {
    id: number;
    user_id: number;
    folder_id: number | null;
    file_id: string;
    file_unique_id: string;
    file_name: string;
    file_size: number;
    mime_type: string | null;
    file_type: 'video' | 'audio' | 'document' | 'image';
    duration: number | null;
    width: number | null;
    height: number | null;
    created_at: string;
    updated_at: string;
    stream_url: string;
    thumbnail_url: string | null;
    last_pos?: number;
    public_hash?: string;
    public_stream_url?: string;
}

export interface FileListResponse {
    files: TelegramFile[];
    total: number;
    page: number;
    per_page: number;
}

export interface BotInfo {
    username: string;
    name?: string;
    server_version: string;
}

export interface LoginCodeResponse {
    code: string;
    expires_at: string;
}

export interface StorageStats {
    total_size: number;
    limit: number;
}

export interface StorageStats {
    total_size: number;
    limit: number;
}

export interface StorageStats {
    total_size: number;
    limit: number;
}

export interface StorageStats {
    total_size: number;
    limit: number;
}

export interface AuthResponse {
    access_token: string;
    refresh_token: string;
    user: User;
}

// Split-origin support: when the SPA is served from a static host (Cloudflare Pages) the API
// lives on a different origin. Supply it via VITE_API_BASE_URL at build time (e.g.
// https://stream.bugvector.uz). Unset -> '' so relative '/api' still works behind the local
// vite dev proxy / same-origin Nginx. Mirrors platform/cinema/src/lib/api.ts.
export const API_ORIGIN = import.meta.env.VITE_API_BASE_URL ?? '';
const API_BASE = `${API_ORIGIN}/api`;

// API client
export const api = axios.create({
    baseURL: API_BASE,
});

// Add auth token to requests
api.interceptors.request.use((config) => {
    const token = localStorage.getItem('access_token');
    if (token) {
        config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
});

// Queue for failed requests during token refresh
let isRefreshing = false;
let failedQueue: Array<{
    resolve: (token: string) => void;
    reject: (error: any) => void;
}> = [];

const processQueue = (error: any, token: string | null = null) => {
    failedQueue.forEach((prom) => {
        if (error) {
            prom.reject(error);
        } else {
            prom.resolve(token!);
        }
    });

    failedQueue = [];
};

// Handle 401 and 429 errors
api.interceptors.response.use(
    (response) => response,
    async (error) => {
        const originalRequest = error.config;

        if (error.response?.status === 401 && !originalRequest._retry) {
            if (originalRequest.url.includes('/auth/refresh')) {
                // Refresh token itself failed/expired - clear everything
                localStorage.removeItem('access_token');
                localStorage.removeItem('refresh_token');
                localStorage.removeItem('user');
                window.location.href = '/login';
                return Promise.reject(error);
            }

            if (isRefreshing) {
                return new Promise(function (resolve, reject) {
                    failedQueue.push({ resolve, reject });
                })
                    .then((token) => {
                        originalRequest.headers['Authorization'] = 'Bearer ' + token;
                        return api(originalRequest);
                    })
                    .catch((err) => {
                        return Promise.reject(err);
                    });
            }

            originalRequest._retry = true;
            isRefreshing = true;

            try {
                const refreshToken = localStorage.getItem('refresh_token');
                if (!refreshToken) {
                    throw new Error('No refresh token available');
                }

                // Bypasses the `api` instance (avoids the interceptor recursing), so it must
                // target the same absolute base as the api client, not a bare relative '/api'.
                const { data } = await axios.post(`${API_BASE}/auth/refresh`, {
                    refresh_token: refreshToken,
                });

                const { access_token, refresh_token } = data;

                localStorage.setItem('access_token', access_token);
                localStorage.setItem('refresh_token', refresh_token);

                api.defaults.headers.common['Authorization'] = 'Bearer ' + access_token;
                originalRequest.headers['Authorization'] = 'Bearer ' + access_token;

                processQueue(null, access_token);
                return api(originalRequest);
            } catch (err) {
                processQueue(err, null);
                localStorage.removeItem('access_token');
                localStorage.removeItem('refresh_token');
                localStorage.removeItem('user');
                window.location.href = '/login';
                return Promise.reject(err);
            } finally {
                isRefreshing = false;
            }
        } else if (error.response?.status === 429) {
            console.log('[API] 429 Too Many Requests - rate limited');
            error.message = 'Too many requests. Please wait a moment and try again.';
        }
        
        return Promise.reject(error);
    }
);

// ============== Auth Hooks ==============

export const useCurrentUser = () => {
    return useQuery({
        queryKey: ['currentUser'],
        queryFn: async () => {
            const { data } = await api.get<User>('/auth/me');
            return data;
        },
        retry: false,
    });
};

export const useLogoutAll = () => {
    return useMutation({
        mutationFn: async () => {
            await api.post('/auth/logout-all');
        },
    });
};

export const useBotInfo = () => {
    return useQuery({
        queryKey: ['botInfo'],
        queryFn: async () => {
            const { data } = await api.get<BotInfo>('/auth/bot/info');
            return data;
        },
        staleTime: Infinity, // Bot info doesn't change during session
    });
};

export const useGenerateLoginCode = () => {
    return useMutation({
        mutationFn: async () => {
            const { data } = await api.post<LoginCodeResponse>('/auth/generate-code');
            return data;
        },
    });
};

export const useVerifyLoginCode = () => {
    return useMutation({
        mutationFn: async (code: string) => {
            const { data } = await api.post<AuthResponse>('/auth/verify-code', { code });
            return data;
        },
    });
};

// ============== Files Hooks ==============

export const useFiles = (folderId?: number | null, fileType?: string, search?: string, page = 1) => {
    return useQuery({
        queryKey: ['files', folderId, fileType, search, page],
        queryFn: async () => {
            const params: Record<string, any> = {};
            if (folderId !== undefined) params.folder_id = folderId;
            if (fileType) params.file_type = fileType;
            if (search) params.search = search;
            params.page = page;
            params.per_page = 50; // Load 50 files per page
            const { data } = await api.get<FileListResponse>('/files', { params });
            return data;
        },
        staleTime: 30000, // Keep data fresh for 30s to avoid over-fetching
    });
};

export const useFile = (fileId: number) => {
    return useQuery({
        queryKey: ['file', fileId],
        queryFn: async () => {
            const { data } = await api.get<TelegramFile>(`/files/${fileId}`);
            return data;
        },
        enabled: !!fileId,
    });
};

export const useUpdateFile = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async ({ id, ...data }: { id: number; file_name?: string; folder_id?: number | null }) => {
            const { data: result } = await api.patch<TelegramFile>(`/files/${id}`, data);
            return result;
        },
        onSuccess: () => {
            // Invalidate both files and folders to ensure UI updates for moves
            queryClient.invalidateQueries({ queryKey: ['files'] });
            queryClient.invalidateQueries({ queryKey: ['folders'] });
            queryClient.invalidateQueries({ queryKey: ['folderTree'] });
        },
    });
};

export const useDeleteFile = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async (id: number) => {
            await api.delete(`/files/${id}`);
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['files'] });
        },
    });
};

export const useDeleteFiles = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async (ids: number[]) => {
            await api.post('/files/batch-delete', ids as any); // Axios automatically handles array as JSON body
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['files'] });
             queryClient.invalidateQueries({ queryKey: ['folders'] }); // Files might be inside folders affecting counts
             queryClient.invalidateQueries({ queryKey: ['storage'] });
        },
    });
};

export const useMoveFiles = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async ({ ids, folderId }: { ids: number[]; folderId: number | null }) => {
            await api.post('/files/batch-move', { ids, folder_id: folderId });
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['files'] });
            queryClient.invalidateQueries({ queryKey: ['folders'] });
            queryClient.invalidateQueries({ queryKey: ['folderTree'] });
        },
    });
};

export const useRecentFiles = (limit = 20) => {
    return useQuery<FileListResponse>({
        queryKey: ['files', 'recent', limit],
        queryFn: async () => {
             const { data } = await api.get<FileListResponse>('/files/recent', { params: { limit } });
             return data;
        },
    });
};

export const useContinueWatching = (limit = 20) => {
    return useQuery<FileListResponse>({
        queryKey: ['files', 'continue-watching', limit],
        queryFn: async () => {
             const { data } = await api.get<FileListResponse>('/files/continue-watching', { params: { limit } });
             return data;
        },
    });
};

export const useStorageStats = () => {
    return useQuery<StorageStats>({
        queryKey: ['storage'],
        queryFn: async () => {
             const { data } = await api.get<StorageStats>('/files/storage');
             return data;
        },
        staleTime: 60000,
    });
};

export const useUpdateProgress = () => {
    return useMutation({
        mutationFn: async ({ fileId, position, duration }: { fileId: number; position: number; duration?: number }) => {
            await api.post(`/files/${fileId}/progress`, { position, duration });
        },
    });
};

// ============== Folders Hooks ==============

export const useMoveFolders = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async ({ ids, folderId }: { ids: number[]; folderId: number | null }) => {
            await api.post('/folders/batch-move', { ids, folder_id: folderId });
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['folders'] });
            queryClient.invalidateQueries({ queryKey: ['folderTree'] });
        },
    });
};

export const useFolders = (parentId?: number | null) => {
    return useQuery({
        queryKey: ['folders', parentId],
        queryFn: async () => {
            const params: Record<string, any> = {};
            if (parentId !== undefined) params.parent_id = parentId;
            const { data } = await api.get<Folder[]>('/folders', { params });
            return data;
        },
        staleTime: 60000, // Folders change less often
    });
};

export const useFolderTree = () => {
    return useQuery({
        queryKey: ['folderTree'],
        queryFn: async () => {
            const { data } = await api.get<Folder[]>('/folders/tree');
            return data;
        },
        staleTime: 60000,
    });
};

export const useCreateFolder = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async (data: { name: string; parent_id?: number | null }) => {
            const { data: result } = await api.post<Folder>('/folders', data);
            return result;
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['folders'] });
            queryClient.invalidateQueries({ queryKey: ['folderTree'] });
        },
    });
};

export const useUpdateFolder = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async ({ id, ...data }: { id: number; name?: string; parent_id?: number | null }) => {
            const { data: result } = await api.patch<Folder>(`/folders/${id}`, data);
            return result;
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['folders'] });
            queryClient.invalidateQueries({ queryKey: ['folderTree'] });
        },
    });
};

export const useDeleteFolder = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async ({ id, moveFilesTo }: { id: number; moveFilesTo?: number | null }) => {
            const params = moveFilesTo !== undefined ? { move_files_to: moveFilesTo } : {};
            await api.delete(`/folders/${id}`, { params });
        },
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['folders'] });
            queryClient.invalidateQueries({ queryKey: ['folderTree'] });
            queryClient.invalidateQueries({ queryKey: ['files'] });
        },
    });
};

export const useDeleteFolders = () => {
    const queryClient = useQueryClient();
    return useMutation({
        mutationFn: async ({ ids, moveFilesTo }: { ids: number[]; moveFilesTo?: number | null }) => {
            const params = moveFilesTo !== undefined ? { move_files_to: moveFilesTo } : {};
            await api.post('/folders/batch-delete', ids as any, { params });
        },
        onSuccess: () => {
             queryClient.invalidateQueries({ queryKey: ['folders'] });
             queryClient.invalidateQueries({ queryKey: ['folderTree'] });
             queryClient.invalidateQueries({ queryKey: ['files'] });
             queryClient.invalidateQueries({ queryKey: ['storage'] });
        },
    });
};

// ============== Utilities ==============

export const formatFileSize = (bytes: number): string => {
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let size = bytes;
    let unitIndex = 0;
    while (size >= 1024 && unitIndex < units.length - 1) {
        size /= 1024;
        unitIndex++;
    }
    return `${size.toFixed(1)} ${units[unitIndex]}`;
};

export const formatDuration = (seconds: number | null): string => {
    if (!seconds) return '';
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);
    if (hours > 0) {
        return `${hours}:${minutes.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
    }
    return `${minutes}:${secs.toString().padStart(2, '0')}`;
};

export const getFileIcon = (fileType: string): string => {
    switch (fileType) {
        case 'video': return '🎬';
        case 'audio': return '🎵';
        case 'image': return '🖼️';
        case 'document': return '📄';
        default: return '📎';
    }
};

// ===================== Catalog module (public cinema over core) =====================
// Mirrors the backend /api/catalog DTOs (ADR-006/007). The raw watch-source telegram_file_id is intentionally
// NOT on any catalog DTO (security); the catalog is public (ADR-009) and watch resolves the source server-side
// via the ticket path — the client never receives the stream handle.

export type CatalogContentType = 'movie' | 'series' | 'cartoon';

export interface CatalogItem {
    id: number;
    content_type: CatalogContentType;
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

export interface CatalogEpisode {
    id: number;
    series_content_id: number;
    season_number: number;
    episode_number: number;
    title: string;
    file_type: string;
}

export interface CatalogMediaFile {
    id: number;
    file_type: string;
    file_size: number | null;
    file_name: string | null;
}

export interface CatalogDetail extends CatalogItem {
    episodes: CatalogEpisode[];
    media_files: CatalogMediaFile[];
}

export interface CatalogPage {
    items: CatalogItem[];
    limit: number;
    offset: number;
    has_more: boolean;
}

export interface CatalogBrowseParams {
    content_type?: CatalogContentType;
    genre?: string;
    release_year?: number;
    country?: string;
    min_rating?: number;
    sort_by?: 'rating' | 'views_count' | 'created_at';
    sort_order?: 'asc' | 'desc';
    limit?: number;
    offset?: number;
}

export const useCatalogBrowse = (params: CatalogBrowseParams = {}) => {
    return useQuery({
        queryKey: ['catalog', 'browse', params],
        queryFn: async () => {
            const { data } = await api.get<CatalogPage>('/catalog', { params });
            return data;
        },
        staleTime: 30000,
    });
};

export const useCatalogSearch = (q: string, params: { content_type?: CatalogContentType; limit?: number; offset?: number } = {}) => {
    return useQuery({
        queryKey: ['catalog', 'search', q, params],
        queryFn: async () => {
            const { data } = await api.get<CatalogPage>('/catalog/search', { params: { q, ...params } });
            return data;
        },
        enabled: q.trim().length > 0,
        staleTime: 30000,
    });
};

export const useCatalogItem = (contentId: number) => {
    return useQuery({
        queryKey: ['catalog', 'item', contentId],
        queryFn: async () => {
            const { data } = await api.get<CatalogDetail>(`/catalog/${contentId}`);
            return data;
        },
        enabled: !!contentId,
    });
};

export const useCatalogByCode = (numericId: number) => {
    return useQuery({
        queryKey: ['catalog', 'code', numericId],
        queryFn: async () => {
            const { data } = await api.get<CatalogDetail>(`/catalog/code/${numericId}`);
            return data;
        },
        enabled: !!numericId,
    });
};

export const useRandomCatalog = (enabled = false) => {
    return useQuery({
        queryKey: ['catalog', 'random'],
        queryFn: async () => {
            const { data } = await api.get<CatalogItem>('/catalog/random');
            return data;
        },
        enabled,
    });
};
