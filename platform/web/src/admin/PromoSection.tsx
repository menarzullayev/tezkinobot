/**
 * Promo codes — lists codes with attribution counts and supports create, active-toggle,
 * and a detail/redemptions view over the ADMIN_TOKEN-gated /api/admin/promo endpoints.
 */
import { useState } from 'react';
import { Plus, RefreshCw, Power, PowerOff, ListChecks } from 'lucide-react';
import { AdminPromoItem, adminErrorMessage, useAdminPromos, useTogglePromo } from '../lib/adminApi';
import { useAppStore } from '../lib/store';
import { formatDateTime } from './format';
import PromoFormModal from './PromoFormModal';
import PromoDetailModal from './PromoDetailModal';

export default function PromoSection() {
    const [activeOnly, setActiveOnly] = useState(false);
    const { data, isLoading, isError, error, refetch, isFetching } = useAdminPromos({ active_only: activeOnly });
    const toggleMut = useTogglePromo();
    const addToast = useAppStore((s) => s.addToast);

    const [showCreate, setShowCreate] = useState(false);
    const [detailCode, setDetailCode] = useState<string | null>(null);

    const handleToggle = async (item: AdminPromoItem) => {
        try {
            await toggleMut.mutateAsync({ code: item.code, is_active: !item.is_active });
            addToast(item.is_active ? 'Deactivated.' : 'Activated.', 'success');
        } catch (err) {
            addToast(adminErrorMessage(err), 'error');
        }
    };

    return (
        <div>
            <div className="flex items-center justify-between mb-5 flex-wrap gap-3">
                <div>
                    <h2 className="text-xl font-semibold text-dark-50">Promo codes</h2>
                    <p className="text-sm text-dark-400 mt-0.5">
                        Reel codes and their attribution counts.
                        {data ? <span className="ml-1 text-dark-500">({data.length})</span> : null}
                    </p>
                </div>
                <div className="flex items-center gap-2">
                    <label className="flex items-center gap-2 text-sm text-dark-300 mr-1 cursor-pointer select-none">
                        <input
                            type="checkbox"
                            className="accent-primary-500 w-4 h-4"
                            checked={activeOnly}
                            onChange={(e) => setActiveOnly(e.target.checked)}
                        />
                        Active only
                    </label>
                    <button onClick={() => refetch()} className="btn-secondary flex items-center gap-2" disabled={isFetching}>
                        <RefreshCw className={`w-4 h-4 ${isFetching ? 'animate-spin' : ''}`} />
                        Refresh
                    </button>
                    <button onClick={() => setShowCreate(true)} className="btn-primary flex items-center gap-2">
                        <Plus className="w-4 h-4" />
                        New code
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
                                    <th className="px-4 py-3 font-medium">Code</th>
                                    <th className="px-4 py-3 font-medium">Campaign</th>
                                    <th className="px-4 py-3 font-medium">Source</th>
                                    <th className="px-4 py-3 font-medium">Uses</th>
                                    <th className="px-4 py-3 font-medium">Redemptions</th>
                                    <th className="px-4 py-3 font-medium">Expires</th>
                                    <th className="px-4 py-3 font-medium">Status</th>
                                    <th className="px-4 py-3 font-medium text-right">Actions</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.map((item) => (
                                    <tr
                                        key={item.id}
                                        className="border-b border-white/[0.04] last:border-0 hover:bg-white/[0.02] transition-colors"
                                    >
                                        <td className="px-4 py-3 font-mono font-medium text-dark-50">{item.code}</td>
                                        <td className="px-4 py-3 text-dark-300">{item.campaign || <span className="text-dark-600">—</span>}</td>
                                        <td className="px-4 py-3 text-dark-300">{item.source || <span className="text-dark-600">—</span>}</td>
                                        <td className="px-4 py-3 text-dark-300">
                                            {item.uses_count}
                                            {item.max_uses !== null ? <span className="text-dark-500"> / {item.max_uses}</span> : <span className="text-dark-600"> / ∞</span>}
                                        </td>
                                        <td className="px-4 py-3 text-dark-300">{item.redemption_count}</td>
                                        <td className="px-4 py-3 text-dark-300">{item.expires_at ? formatDateTime(item.expires_at) : <span className="text-dark-600">Never</span>}</td>
                                        <td className="px-4 py-3">
                                            {item.is_active ? (
                                                <span className="badge badge-success">Active</span>
                                            ) : (
                                                <span className="badge">Inactive</span>
                                            )}
                                        </td>
                                        <td className="px-4 py-3">
                                            <div className="flex items-center justify-end gap-1">
                                                <button onClick={() => setDetailCode(item.code)} className="btn-icon" title="View redemptions">
                                                    <ListChecks className="w-4 h-4" />
                                                </button>
                                                <button
                                                    onClick={() => handleToggle(item)}
                                                    className="btn-icon"
                                                    title={item.is_active ? 'Deactivate' : 'Activate'}
                                                    disabled={toggleMut.isPending}
                                                >
                                                    {item.is_active ? <PowerOff className="w-4 h-4" /> : <Power className="w-4 h-4" />}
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

            {showCreate && (
                <PromoFormModal
                    onClose={() => setShowCreate(false)}
                    onDone={(msg) => {
                        addToast(msg, 'success');
                        setShowCreate(false);
                    }}
                />
            )}

            {detailCode && <PromoDetailModal code={detailCode} onClose={() => setDetailCode(null)} />}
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
            <p className="text-red-400 font-medium mb-1">Could not load promo codes</p>
            <p className="text-sm text-dark-400">{message}</p>
        </div>
    );
}

function EmptyState() {
    return (
        <div className="glass-card p-12 text-center">
            <p className="text-dark-300 font-medium mb-1">No promo codes yet</p>
            <p className="text-sm text-dark-500">Mint your first reel code.</p>
        </div>
    );
}
