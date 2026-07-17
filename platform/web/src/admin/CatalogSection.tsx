/**
 * Catalog management — lists ALL content (incl. unpublished drafts) with create / edit /
 * publish-toggle / delete actions over the ADMIN_TOKEN-gated /api/admin/catalog endpoints.
 */
import { useState } from 'react';
import { Plus, Pencil, Trash2, Eye, EyeOff, RefreshCw, Star } from 'lucide-react';
import {
    AdminCatalogItem,
    adminErrorMessage,
    useAdminCatalog,
    useDeleteCatalog,
    useSetPublished,
} from '../lib/adminApi';
import { useAppStore } from '../lib/store';
import CatalogFormModal from './CatalogFormModal';
import ConfirmDialog from './ConfirmDialog';

export default function CatalogSection() {
    const { data, isLoading, isError, error, refetch, isFetching } = useAdminCatalog();
    const setPublished = useSetPublished();
    const deleteMut = useDeleteCatalog();
    const addToast = useAppStore((s) => s.addToast);

    const [formState, setFormState] = useState<{ mode: 'create' | 'edit'; item?: AdminCatalogItem } | null>(null);
    const [pendingDelete, setPendingDelete] = useState<AdminCatalogItem | null>(null);

    const handleTogglePublish = async (item: AdminCatalogItem) => {
        try {
            await setPublished.mutateAsync({ id: item.id, published: !item.is_published });
            addToast(item.is_published ? 'Unpublished.' : 'Published.', 'success');
        } catch (err) {
            addToast(adminErrorMessage(err), 'error');
        }
    };

    const handleDelete = async () => {
        if (!pendingDelete) return;
        try {
            await deleteMut.mutateAsync(pendingDelete.id);
            addToast('Content deleted.', 'success');
            setPendingDelete(null);
        } catch (err) {
            addToast(adminErrorMessage(err), 'error');
        }
    };

    return (
        <div>
            <div className="flex items-center justify-between mb-5">
                <div>
                    <h2 className="text-xl font-semibold text-dark-50">Catalog</h2>
                    <p className="text-sm text-dark-400 mt-0.5">
                        All content, including unpublished drafts.
                        {data ? <span className="ml-1 text-dark-500">({data.length})</span> : null}
                    </p>
                </div>
                <div className="flex items-center gap-2">
                    <button onClick={() => refetch()} className="btn-secondary flex items-center gap-2" disabled={isFetching}>
                        <RefreshCw className={`w-4 h-4 ${isFetching ? 'animate-spin' : ''}`} />
                        Refresh
                    </button>
                    <button onClick={() => setFormState({ mode: 'create' })} className="btn-primary flex items-center gap-2">
                        <Plus className="w-4 h-4" />
                        New content
                    </button>
                </div>
            </div>

            {isLoading ? (
                <TableSkeleton />
            ) : isError ? (
                <ErrorState message={adminErrorMessage(error)} />
            ) : !data || data.length === 0 ? (
                <EmptyState />
            ) : (
                <div className="glass-card overflow-hidden">
                    <div className="overflow-x-auto">
                        <table className="w-full text-sm">
                            <thead>
                                <tr className="text-left text-xs uppercase tracking-wider text-dark-400 border-b border-white/[0.06]">
                                    <th className="px-4 py-3 font-medium">Title</th>
                                    <th className="px-4 py-3 font-medium">Numeric ID</th>
                                    <th className="px-4 py-3 font-medium">Type</th>
                                    <th className="px-4 py-3 font-medium">Status</th>
                                    <th className="px-4 py-3 font-medium">Rating</th>
                                    <th className="px-4 py-3 font-medium">Genre</th>
                                    <th className="px-4 py-3 font-medium">Year</th>
                                    <th className="px-4 py-3 font-medium text-right">Actions</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.map((item) => (
                                    <tr
                                        key={item.id}
                                        className="border-b border-white/[0.04] last:border-0 hover:bg-white/[0.02] transition-colors"
                                    >
                                        <td className="px-4 py-3">
                                            <div className="font-medium text-dark-50">{item.title}</div>
                                            {item.custom_code && (
                                                <div className="text-xs text-dark-500 font-mono mt-0.5">{item.custom_code}</div>
                                            )}
                                        </td>
                                        <td className="px-4 py-3 text-dark-300 font-mono">{item.numeric_id}</td>
                                        <td className="px-4 py-3">
                                            <span className="badge capitalize">{item.content_type}</span>
                                        </td>
                                        <td className="px-4 py-3">
                                            {item.is_published ? (
                                                <span className="badge badge-success">Published</span>
                                            ) : (
                                                <span className="badge">Draft</span>
                                            )}
                                        </td>
                                        <td className="px-4 py-3 text-dark-300">
                                            {item.rating !== null ? (
                                                <span className="inline-flex items-center gap-1">
                                                    <Star className="w-3.5 h-3.5 text-primary-400" />
                                                    {item.rating.toFixed(1)}
                                                </span>
                                            ) : (
                                                <span className="text-dark-600">—</span>
                                            )}
                                        </td>
                                        <td className="px-4 py-3 text-dark-300">{item.genre || <span className="text-dark-600">—</span>}</td>
                                        <td className="px-4 py-3 text-dark-300">{item.release_year || <span className="text-dark-600">—</span>}</td>
                                        <td className="px-4 py-3">
                                            <div className="flex items-center justify-end gap-1">
                                                <button
                                                    onClick={() => handleTogglePublish(item)}
                                                    className="btn-icon"
                                                    title={item.is_published ? 'Unpublish' : 'Publish'}
                                                    disabled={setPublished.isPending}
                                                >
                                                    {item.is_published ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                                                </button>
                                                <button
                                                    onClick={() => setFormState({ mode: 'edit', item })}
                                                    className="btn-icon"
                                                    title="Edit"
                                                >
                                                    <Pencil className="w-4 h-4" />
                                                </button>
                                                <button
                                                    onClick={() => setPendingDelete(item)}
                                                    className="btn-icon hover:text-red-400"
                                                    title="Delete"
                                                >
                                                    <Trash2 className="w-4 h-4" />
                                                </button>
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
            )}

            {formState && (
                <CatalogFormModal
                    mode={formState.mode}
                    item={formState.item}
                    onClose={() => setFormState(null)}
                    onDone={(msg) => {
                        addToast(msg, 'success');
                        setFormState(null);
                    }}
                />
            )}

            {pendingDelete && (
                <ConfirmDialog
                    title="Delete content"
                    message={
                        <>
                            Delete <span className="text-dark-50 font-medium">"{pendingDelete.title}"</span>? This cascades
                            its episodes and media files and cannot be undone.
                        </>
                    }
                    confirmLabel="Delete"
                    danger
                    busy={deleteMut.isPending}
                    onConfirm={handleDelete}
                    onClose={() => setPendingDelete(null)}
                />
            )}
        </div>
    );
}

function TableSkeleton() {
    return (
        <div className="glass-card p-4 space-y-3">
            {Array.from({ length: 6 }).map((_, i) => (
                <div key={i} className="h-10 skeleton rounded-lg" />
            ))}
        </div>
    );
}

function ErrorState({ message }: { message: string }) {
    return (
        <div className="glass-card p-8 text-center">
            <p className="text-red-400 font-medium mb-1">Could not load catalog</p>
            <p className="text-sm text-dark-400">{message}</p>
        </div>
    );
}

function EmptyState() {
    return (
        <div className="glass-card p-12 text-center">
            <p className="text-dark-300 font-medium mb-1">No content yet</p>
            <p className="text-sm text-dark-500">Create your first movie, series, or cartoon.</p>
        </div>
    );
}
