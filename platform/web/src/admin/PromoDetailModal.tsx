/** Promo code detail + its redemptions (GET /api/admin/promo/{code}). Read-only view. */
import { X, Ticket } from 'lucide-react';
import { adminErrorMessage, usePromoDetail } from '../lib/adminApi';
import { formatDateTime } from './format';

export default function PromoDetailModal({ code, onClose }: { code: string; onClose: () => void }) {
    const { data, isLoading, isError, error } = usePromoDetail(code);

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
            <div className="glass-panel w-full max-w-lg max-h-[90vh] overflow-y-auto p-6 animate-slide-up">
                <div className="flex items-center justify-between mb-5">
                    <h2 className="text-lg font-semibold flex items-center gap-2">
                        <Ticket className="w-5 h-5 text-primary-400" />
                        <span className="font-mono">{code}</span>
                    </h2>
                    <button onClick={onClose} className="btn-icon" aria-label="Close">
                        <X className="w-5 h-5" />
                    </button>
                </div>

                {isLoading ? (
                    <div className="space-y-3">
                        {Array.from({ length: 4 }).map((_, i) => (
                            <div key={i} className="h-10 skeleton rounded-lg" />
                        ))}
                    </div>
                ) : isError ? (
                    <p className="text-sm text-red-400">{adminErrorMessage(error)}</p>
                ) : data ? (
                    <div className="space-y-5">
                        <div className="grid grid-cols-2 gap-3 text-sm">
                            <Meta label="Campaign" value={data.campaign || '—'} />
                            <Meta label="Source" value={data.source || '—'} />
                            <Meta label="Target content ID" value={data.content_id !== null ? String(data.content_id) : '—'} />
                            <Meta label="Status" value={data.is_active ? 'Active' : 'Inactive'} />
                            <Meta label="Uses" value={`${data.uses_count}${data.max_uses !== null ? ` / ${data.max_uses}` : ''}`} />
                            <Meta label="Redemptions" value={String(data.redemption_count)} />
                            <Meta label="Expires" value={data.expires_at ? formatDateTime(data.expires_at) : 'Never'} />
                            <Meta label="Created" value={formatDateTime(data.created_at)} />
                        </div>

                        <div>
                            <h3 className="text-xs font-medium uppercase tracking-wider text-dark-400 mb-2">
                                Redemptions ({data.redemptions.length})
                            </h3>
                            {data.redemptions.length === 0 ? (
                                <p className="text-sm text-dark-500 py-4 text-center glass-card">No redemptions yet.</p>
                            ) : (
                                <div className="glass-card overflow-hidden">
                                    <table className="w-full text-sm">
                                        <thead>
                                            <tr className="text-left text-xs uppercase tracking-wider text-dark-400 border-b border-white/[0.06]">
                                                <th className="px-4 py-2.5 font-medium">User ref</th>
                                                <th className="px-4 py-2.5 font-medium">Content ID</th>
                                                <th className="px-4 py-2.5 font-medium">Redeemed at</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {data.redemptions.map((r, i) => (
                                                <tr key={i} className="border-b border-white/[0.04] last:border-0">
                                                    <td className="px-4 py-2.5 font-mono text-dark-300">{r.user_ref}</td>
                                                    <td className="px-4 py-2.5 text-dark-300">
                                                        {r.content_id !== null ? r.content_id : <span className="text-dark-600">—</span>}
                                                    </td>
                                                    <td className="px-4 py-2.5 text-dark-300">{formatDateTime(r.redeemed_at)}</td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}
                        </div>
                    </div>
                ) : null}
            </div>
        </div>
    );
}

function Meta({ label, value }: { label: string; value: string }) {
    return (
        <div>
            <div className="text-xs text-dark-500">{label}</div>
            <div className="text-dark-100 mt-0.5">{value}</div>
        </div>
    );
}
