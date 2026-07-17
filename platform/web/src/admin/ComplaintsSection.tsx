/**
 * Complaints — copyright / abuse reports over the ADMIN_TOKEN-gated /api/admin/complaints
 * endpoints (ADR-013). Lists reports newest-first with a status filter and offset paging,
 * and lets the operator dispose of an open report: hide (unpublish the film), delete (remove
 * it), or dismiss. Hide/delete are confirmed via the shared ConfirmDialog.
 */
import { useState } from 'react';
import { RefreshCw, EyeOff, Trash2, X, ChevronLeft, ChevronRight } from 'lucide-react';
import {
    AdminComplaintItem,
    ComplaintAction,
    ComplaintStatus,
    adminErrorMessage,
    useAdminComplaints,
    useActionComplaint,
} from '../lib/adminApi';
import { useAppStore } from '../lib/store';
import { formatDateTime } from './format';
import ConfirmDialog from './ConfirmDialog';

const PAGE_SIZE = 50;

const STATUS_FILTERS: Array<{ value: ComplaintStatus | 'all'; label: string }> = [
    { value: 'all', label: 'All' },
    { value: 'open', label: 'Open' },
    { value: 'dismissed', label: 'Dismissed' },
    { value: 'actioned', label: 'Actioned' },
];

const ACTION_COPY: Record<ComplaintAction, { verb: string; done: string }> = {
    hide: { verb: 'Hide', done: 'Film hidden.' },
    delete: { verb: 'Delete', done: 'Film deleted.' },
    dismiss: { verb: 'Dismiss', done: 'Complaint dismissed.' },
};

export default function ComplaintsSection() {
    const [status, setStatus] = useState<ComplaintStatus | 'all'>('open');
    const [offset, setOffset] = useState(0);
    const [pending, setPending] = useState<{ item: AdminComplaintItem; action: ComplaintAction } | null>(null);

    const { data, isLoading, isError, error, refetch, isFetching } = useAdminComplaints({
        status: status === 'all' ? undefined : status,
        limit: PAGE_SIZE,
        offset,
    });
    const actionMut = useActionComplaint();
    const addToast = useAppStore((s) => s.addToast);

    const changeStatus = (next: ComplaintStatus | 'all') => {
        setStatus(next);
        setOffset(0);
    };

    // Dismiss runs immediately; hide/delete route through the confirm dialog first.
    const runAction = async (item: AdminComplaintItem, action: ComplaintAction) => {
        try {
            await actionMut.mutateAsync({ id: item.id, action });
            addToast(ACTION_COPY[action].done, 'success');
            setPending(null);
        } catch (err) {
            addToast(adminErrorMessage(err), 'error');
        }
    };

    const onAction = (item: AdminComplaintItem, action: ComplaintAction) => {
        if (action === 'dismiss') {
            void runAction(item, action);
        } else {
            setPending({ item, action });
        }
    };

    const page = Math.floor(offset / PAGE_SIZE) + 1;
    const hasNext = !!data && data.length === PAGE_SIZE;

    return (
        <div>
            <div className="flex items-center justify-between mb-5 flex-wrap gap-3">
                <div>
                    <h2 className="text-xl font-semibold text-dark-50">Complaints</h2>
                    <p className="text-sm text-dark-400 mt-0.5">
                        Copyright and abuse reports, newest first.
                        {data ? <span className="ml-1 text-dark-500">({data.length})</span> : null}
                    </p>
                </div>
                <div className="flex items-center gap-2 flex-wrap">
                    <div className="flex items-center gap-1 rounded-lg bg-dark-900/60 border border-white/[0.06] p-0.5">
                        {STATUS_FILTERS.map((f) => (
                            <button
                                key={f.value}
                                onClick={() => changeStatus(f.value)}
                                className={`px-3 py-1.5 text-sm font-medium rounded-md transition-colors ${
                                    status === f.value
                                        ? 'bg-primary-500/15 text-primary-300'
                                        : 'text-dark-400 hover:text-dark-200'
                                }`}
                            >
                                {f.label}
                            </button>
                        ))}
                    </div>
                    <button onClick={() => refetch()} className="btn-secondary flex items-center gap-2" disabled={isFetching}>
                        <RefreshCw className={`w-4 h-4 ${isFetching ? 'animate-spin' : ''}`} />
                        Refresh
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
                                    <th className="px-4 py-3 font-medium">Film</th>
                                    <th className="px-4 py-3 font-medium">Reason</th>
                                    <th className="px-4 py-3 font-medium">Reporter</th>
                                    <th className="px-4 py-3 font-medium">Status</th>
                                    <th className="px-4 py-3 font-medium">Reports</th>
                                    <th className="px-4 py-3 font-medium">Created</th>
                                    <th className="px-4 py-3 font-medium text-right">Actions</th>
                                </tr>
                            </thead>
                            <tbody>
                                {data.map((item) => (
                                    <tr
                                        key={item.id}
                                        className="border-b border-white/[0.04] last:border-0 hover:bg-white/[0.02] transition-colors align-top"
                                    >
                                        <td className="px-4 py-3 font-mono text-dark-50 whitespace-nowrap">#{item.numeric_id}</td>
                                        <td className="px-4 py-3 text-dark-300 max-w-xs">
                                            <span className="line-clamp-3 whitespace-pre-wrap break-words">{item.reason}</span>
                                        </td>
                                        <td className="px-4 py-3 text-dark-300 whitespace-nowrap">
                                            {item.reporter_ref !== null ? (
                                                <span className="font-mono">{item.reporter_ref}</span>
                                            ) : (
                                                <span className="text-dark-600">Anonymous</span>
                                            )}
                                        </td>
                                        <td className="px-4 py-3">
                                            <StatusBadge status={item.status} actionTaken={item.action_taken} />
                                        </td>
                                        <td className="px-4 py-3 text-dark-300">{item.film_complaint_count}</td>
                                        <td className="px-4 py-3 text-dark-300 whitespace-nowrap">{formatDateTime(item.created_at)}</td>
                                        <td className="px-4 py-3">
                                            {item.status === 'open' ? (
                                                <div className="flex items-center justify-end gap-1">
                                                    <button
                                                        onClick={() => onAction(item, 'hide')}
                                                        className="btn-icon"
                                                        title="Hide film (unpublish)"
                                                        disabled={actionMut.isPending}
                                                    >
                                                        <EyeOff className="w-4 h-4" />
                                                    </button>
                                                    <button
                                                        onClick={() => onAction(item, 'delete')}
                                                        className="btn-icon hover:text-red-400"
                                                        title="Delete film"
                                                        disabled={actionMut.isPending}
                                                    >
                                                        <Trash2 className="w-4 h-4" />
                                                    </button>
                                                    <button
                                                        onClick={() => onAction(item, 'dismiss')}
                                                        className="btn-icon"
                                                        title="Dismiss complaint"
                                                        disabled={actionMut.isPending}
                                                    >
                                                        <X className="w-4 h-4" />
                                                    </button>
                                                </div>
                                            ) : (
                                                <div className="text-right text-dark-600">—</div>
                                            )}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>

                    <div className="flex items-center justify-between px-4 py-3 border-t border-white/[0.06]">
                        <span className="text-xs text-dark-500">Page {page}</span>
                        <div className="flex items-center gap-2">
                            <button
                                onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
                                className="btn-icon"
                                title="Previous page"
                                disabled={offset === 0 || isFetching}
                            >
                                <ChevronLeft className="w-4 h-4" />
                            </button>
                            <button
                                onClick={() => setOffset((o) => o + PAGE_SIZE)}
                                className="btn-icon"
                                title="Next page"
                                disabled={!hasNext || isFetching}
                            >
                                <ChevronRight className="w-4 h-4" />
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {pending && (
                <ConfirmDialog
                    title={pending.action === 'delete' ? 'Delete film' : 'Hide film'}
                    message={
                        pending.action === 'delete' ? (
                            <>
                                Delete film <span className="text-dark-50 font-mono">#{pending.item.numeric_id}</span>? This
                                removes it and its media, and cannot be undone. The complaint is marked actioned.
                            </>
                        ) : (
                            <>
                                Hide film <span className="text-dark-50 font-mono">#{pending.item.numeric_id}</span>? It is
                                unpublished from the catalog and the complaint is marked actioned.
                            </>
                        )
                    }
                    confirmLabel={ACTION_COPY[pending.action].verb}
                    danger={pending.action === 'delete'}
                    busy={actionMut.isPending}
                    onConfirm={() => runAction(pending.item, pending.action)}
                    onClose={() => setPending(null)}
                />
            )}
        </div>
    );
}

function StatusBadge({ status, actionTaken }: { status: string; actionTaken: string | null }) {
    if (status === 'open') return <span className="badge badge-primary">Open</span>;
    if (status === 'actioned') {
        return (
            <span className="badge badge-success capitalize">
                {actionTaken ? `Actioned · ${actionTaken}` : 'Actioned'}
            </span>
        );
    }
    if (status === 'dismissed') return <span className="badge">Dismissed</span>;
    return <span className="badge capitalize">{status}</span>;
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
            <p className="text-red-400 font-medium mb-1">Could not load complaints</p>
            <p className="text-sm text-dark-400">{message}</p>
        </div>
    );
}

function EmptyState() {
    return (
        <div className="glass-card p-12 text-center">
            <p className="text-dark-300 font-medium mb-1">No complaints</p>
            <p className="text-sm text-dark-500">Nothing to review for this filter.</p>
        </div>
    );
}
