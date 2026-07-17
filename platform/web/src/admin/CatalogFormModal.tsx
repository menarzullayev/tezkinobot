/**
 * Create / edit modal for catalog content. Fields mirror core MediaContentCreate / MediaContentUpdate.
 * - Create: all fields, incl. content_type + numeric_id (immutable) and the initial is_published draft flag.
 * - Edit: metadata only — content_type/numeric_id are immutable, and publish state has a dedicated toggle
 *   in the table, so it is intentionally omitted here. Only changed fields are sent (PATCH diff).
 */
import { useMemo, useState } from 'react';
import { X, Film } from 'lucide-react';
import {
    AdminCatalogCreate,
    AdminCatalogItem,
    AdminCatalogUpdate,
    AdminContentType,
    adminErrorMessage,
    useCreateCatalog,
    useUpdateCatalog,
} from '../lib/adminApi';

interface Props {
    mode: 'create' | 'edit';
    item?: AdminCatalogItem;
    onClose: () => void;
    onDone: (msg: string) => void;
}

interface FormState {
    content_type: AdminContentType;
    numeric_id: string;
    title: string;
    custom_code: string;
    description: string;
    rating: string;
    genre: string;
    release_year: string;
    country: string;
    thumbnail_file_id: string;
    language: string;
    is_published: boolean;
    season_count: string;
    episode_count: string;
    is_animated_series: boolean;
}

const numOrEmpty = (v: number | null | undefined): string => (v === null || v === undefined ? '' : String(v));

function initialState(item?: AdminCatalogItem): FormState {
    return {
        content_type: (item?.content_type as AdminContentType) ?? 'movie',
        numeric_id: numOrEmpty(item?.numeric_id),
        title: item?.title ?? '',
        custom_code: item?.custom_code ?? '',
        description: item?.description ?? '',
        rating: numOrEmpty(item?.rating),
        genre: item?.genre ?? '',
        release_year: numOrEmpty(item?.release_year),
        country: item?.country ?? '',
        thumbnail_file_id: item?.thumbnail_file_id ?? '',
        language: item?.language ?? 'english',
        is_published: item?.is_published ?? false,
        season_count: '',
        episode_count: '',
        is_animated_series: false,
    };
}

export default function CatalogFormModal({ mode, item, onClose, onDone }: Props) {
    const [form, setForm] = useState<FormState>(() => initialState(item));
    const [error, setError] = useState<string | null>(null);
    const createMut = useCreateCatalog();
    const updateMut = useUpdateCatalog();
    const busy = createMut.isPending || updateMut.isPending;

    const effectiveType = mode === 'edit' ? (item?.content_type as AdminContentType) : form.content_type;
    const isSeriesLike = effectiveType === 'series' || effectiveType === 'cartoon';

    const set = <K extends keyof FormState>(key: K, value: FormState[K]) =>
        setForm((f) => ({ ...f, [key]: value }));

    // Client-side bounds validation — surfaces obvious errors before the round-trip.
    const clientError = useMemo<string | null>(() => {
        if (!form.title.trim()) return 'Title is required.';
        if (mode === 'create') {
            const nid = Number(form.numeric_id);
            if (!form.numeric_id.trim() || !Number.isInteger(nid) || nid < 1) return 'Numeric ID must be an integer ≥ 1.';
        }
        if (form.rating.trim()) {
            const r = Number(form.rating);
            if (Number.isNaN(r) || r < 0 || r > 10) return 'Rating must be between 0 and 10.';
        }
        if (form.release_year.trim()) {
            const y = Number(form.release_year);
            if (!Number.isInteger(y) || y < 1888 || y > 2100) return 'Release year must be between 1888 and 2100.';
        }
        for (const [k, label] of [
            ['season_count', 'Season count'],
            ['episode_count', 'Episode count'],
        ] as const) {
            const raw = form[k];
            if (raw.trim()) {
                const n = Number(raw);
                if (!Number.isInteger(n) || n < 0) return `${label} must be an integer ≥ 0.`;
            }
        }
        return null;
    }, [form, mode]);

    const buildCreatePayload = (): AdminCatalogCreate => {
        const p: AdminCatalogCreate = {
            content_type: form.content_type,
            numeric_id: Number(form.numeric_id),
            title: form.title.trim(),
            is_published: form.is_published,
            language: form.language.trim() || 'english',
        };
        if (form.custom_code.trim()) p.custom_code = form.custom_code.trim();
        if (form.description.trim()) p.description = form.description.trim();
        if (form.rating.trim()) p.rating = Number(form.rating);
        if (form.genre.trim()) p.genre = form.genre.trim();
        if (form.release_year.trim()) p.release_year = Number(form.release_year);
        if (form.country.trim()) p.country = form.country.trim();
        if (form.thumbnail_file_id.trim()) p.thumbnail_file_id = form.thumbnail_file_id.trim();
        if (isSeriesLike) {
            if (form.season_count.trim()) p.season_count = Number(form.season_count);
            if (form.episode_count.trim()) p.episode_count = Number(form.episode_count);
            if (effectiveType === 'series') p.is_animated_series = form.is_animated_series;
        }
        return p;
    };

    // Diff against the loaded item; empty text field over a previous value clears it (null).
    const buildUpdatePayload = (): AdminCatalogUpdate => {
        if (!item) return {};
        const patch: AdminCatalogUpdate = {};
        const textDiff = (key: keyof AdminCatalogUpdate, cur: string, orig: string | null) => {
            const trimmed = cur.trim();
            if (trimmed !== (orig ?? '')) (patch as any)[key] = trimmed === '' ? null : trimmed;
        };
        if (form.title.trim() !== item.title) patch.title = form.title.trim();
        textDiff('custom_code', form.custom_code, item.custom_code);
        textDiff('description', form.description, item.description);
        textDiff('genre', form.genre, item.genre);
        textDiff('country', form.country, item.country);
        textDiff('thumbnail_file_id', form.thumbnail_file_id, item.thumbnail_file_id);
        if (form.language.trim() && form.language.trim() !== item.language) patch.language = form.language.trim();

        const ratingCur = form.rating.trim() === '' ? null : Number(form.rating);
        if (ratingCur !== item.rating) patch.rating = ratingCur;
        const yearCur = form.release_year.trim() === '' ? null : Number(form.release_year);
        if (yearCur !== item.release_year) patch.release_year = yearCur;

        if (isSeriesLike) {
            if (form.season_count.trim()) patch.season_count = Number(form.season_count);
            if (form.episode_count.trim()) patch.episode_count = Number(form.episode_count);
            if (effectiveType === 'series' && form.is_animated_series) patch.is_animated_series = true;
        }
        return patch;
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError(null);
        if (clientError) {
            setError(clientError);
            return;
        }
        try {
            if (mode === 'create') {
                await createMut.mutateAsync(buildCreatePayload());
                onDone('Content created.');
            } else if (item) {
                const patch = buildUpdatePayload();
                if (Object.keys(patch).length === 0) {
                    onDone('No changes.');
                    return;
                }
                await updateMut.mutateAsync({ id: item.id, patch });
                onDone('Content updated.');
            }
        } catch (err) {
            setError(adminErrorMessage(err));
        }
    };

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
            <div className="glass-panel w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6 animate-slide-up">
                <div className="flex items-center justify-between mb-5">
                    <h2 className="text-lg font-semibold flex items-center gap-2">
                        <Film className="w-5 h-5 text-primary-400" />
                        {mode === 'create' ? 'New content' : `Edit “${item?.title}”`}
                    </h2>
                    <button onClick={onClose} className="btn-icon" aria-label="Close">
                        <X className="w-5 h-5" />
                    </button>
                </div>

                <form onSubmit={handleSubmit} className="space-y-4">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        {mode === 'create' ? (
                            <Field label="Content type" required>
                                <select
                                    className="input w-full"
                                    value={form.content_type}
                                    onChange={(e) => set('content_type', e.target.value as AdminContentType)}
                                >
                                    <option value="movie">Movie</option>
                                    <option value="series">Series</option>
                                    <option value="cartoon">Cartoon</option>
                                </select>
                            </Field>
                        ) : (
                            <Field label="Content type">
                                <div className="input w-full text-dark-400 capitalize">{item?.content_type}</div>
                            </Field>
                        )}

                        {mode === 'create' ? (
                            <Field label="Numeric ID" required>
                                <input
                                    type="number"
                                    min={1}
                                    className="input w-full"
                                    value={form.numeric_id}
                                    onChange={(e) => set('numeric_id', e.target.value)}
                                    placeholder="e.g. 1024"
                                />
                            </Field>
                        ) : (
                            <Field label="Numeric ID">
                                <div className="input w-full text-dark-400">{item?.numeric_id}</div>
                            </Field>
                        )}
                    </div>

                    <Field label="Title" required>
                        <input
                            className="input w-full"
                            value={form.title}
                            maxLength={255}
                            onChange={(e) => set('title', e.target.value)}
                            placeholder="Content title"
                        />
                    </Field>

                    <Field label="Description">
                        <textarea
                            className="input w-full min-h-[80px] resize-y"
                            value={form.description}
                            onChange={(e) => set('description', e.target.value)}
                            placeholder="Optional synopsis"
                        />
                    </Field>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        <Field label="Rating (0–10)">
                            <input
                                type="number"
                                step="0.1"
                                min={0}
                                max={10}
                                className="input w-full"
                                value={form.rating}
                                onChange={(e) => set('rating', e.target.value)}
                            />
                        </Field>
                        <Field label="Genre">
                            <input
                                className="input w-full"
                                maxLength={100}
                                value={form.genre}
                                onChange={(e) => set('genre', e.target.value)}
                            />
                        </Field>
                        <Field label="Release year">
                            <input
                                type="number"
                                min={1888}
                                max={2100}
                                className="input w-full"
                                value={form.release_year}
                                onChange={(e) => set('release_year', e.target.value)}
                            />
                        </Field>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        <Field label="Country">
                            <input
                                className="input w-full"
                                maxLength={100}
                                value={form.country}
                                onChange={(e) => set('country', e.target.value)}
                            />
                        </Field>
                        <Field label="Language">
                            <input
                                className="input w-full"
                                maxLength={50}
                                value={form.language}
                                onChange={(e) => set('language', e.target.value)}
                            />
                        </Field>
                        <Field label="Custom code">
                            <input
                                className="input w-full"
                                maxLength={50}
                                value={form.custom_code}
                                onChange={(e) => set('custom_code', e.target.value)}
                            />
                        </Field>
                    </div>

                    <Field label="Thumbnail file ID">
                        <input
                            className="input w-full font-mono text-sm"
                            maxLength={255}
                            value={form.thumbnail_file_id}
                            onChange={(e) => set('thumbnail_file_id', e.target.value)}
                            placeholder="Telegram file_id of the poster (optional)"
                        />
                    </Field>

                    {isSeriesLike && (
                        <div className="rounded-xl border border-white/[0.06] bg-dark-950/40 p-4 space-y-4">
                            <p className="text-xs font-medium uppercase tracking-wider text-dark-400 capitalize">
                                {effectiveType} details
                            </p>
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                                <Field label="Season count">
                                    <input
                                        type="number"
                                        min={0}
                                        className="input w-full"
                                        value={form.season_count}
                                        onChange={(e) => set('season_count', e.target.value)}
                                    />
                                </Field>
                                <Field label="Episode count">
                                    <input
                                        type="number"
                                        min={0}
                                        className="input w-full"
                                        value={form.episode_count}
                                        onChange={(e) => set('episode_count', e.target.value)}
                                    />
                                </Field>
                            </div>
                            {effectiveType === 'series' && (
                                <label className="flex items-center gap-2.5 cursor-pointer select-none">
                                    <input
                                        type="checkbox"
                                        className="accent-primary-500 w-4 h-4"
                                        checked={form.is_animated_series}
                                        onChange={(e) => set('is_animated_series', e.target.checked)}
                                    />
                                    <span className="text-sm text-dark-200">Animated series</span>
                                </label>
                            )}
                        </div>
                    )}

                    {mode === 'create' && (
                        <label className="flex items-center gap-2.5 cursor-pointer select-none">
                            <input
                                type="checkbox"
                                className="accent-primary-500 w-4 h-4"
                                checked={form.is_published}
                                onChange={(e) => set('is_published', e.target.checked)}
                            />
                            <span className="text-sm text-dark-200">Publish immediately (otherwise saved as draft)</span>
                        </label>
                    )}

                    {error && (
                        <div className="rounded-lg border border-red-500/25 bg-red-500/10 px-3 py-2.5 text-sm text-red-300">
                            {error}
                        </div>
                    )}

                    <div className="flex justify-end gap-3 pt-2">
                        <button type="button" onClick={onClose} className="btn-ghost">
                            Cancel
                        </button>
                        <button type="submit" disabled={busy} className="btn-primary disabled:opacity-50">
                            {busy ? 'Saving…' : mode === 'create' ? 'Create' : 'Save changes'}
                        </button>
                    </div>
                </form>
            </div>
        </div>
    );
}

function Field({ label, required, children }: { label: string; required?: boolean; children: React.ReactNode }) {
    return (
        <label className="block">
            <span className="block text-xs font-medium text-dark-300 mb-1.5">
                {label}
                {required && <span className="text-primary-400 ml-0.5">*</span>}
            </span>
            {children}
        </label>
    );
}
