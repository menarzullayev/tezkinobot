/**
 * Create modal for promo codes. Fields mirror PromoCodeCreate (routers/promo_admin.py).
 * `max_uses` blank = unlimited; the service owns the ">= 1" rule (a 0 surfaces as a backend 400).
 */
import { useState } from 'react';
import { X, Ticket } from 'lucide-react';
import { AdminPromoCreate, adminErrorMessage, useCreatePromo } from '../lib/adminApi';

interface Props {
    onClose: () => void;
    onDone: (msg: string) => void;
}

export default function PromoFormModal({ onClose, onDone }: Props) {
    const [code, setCode] = useState('');
    const [contentId, setContentId] = useState('');
    const [campaign, setCampaign] = useState('');
    const [source, setSource] = useState('');
    const [maxUses, setMaxUses] = useState('');
    const [expiresAt, setExpiresAt] = useState('');
    const [isActive, setIsActive] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const createMut = useCreatePromo();

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError(null);
        if (!code.trim()) {
            setError('Code is required.');
            return;
        }
        if (maxUses.trim()) {
            const n = Number(maxUses);
            if (!Number.isInteger(n) || n < 1) {
                setError('Max uses must be an integer ≥ 1 (leave blank for unlimited).');
                return;
            }
        }
        if (contentId.trim()) {
            const n = Number(contentId);
            if (!Number.isInteger(n) || n < 1) {
                setError('Content ID must be a positive integer.');
                return;
            }
        }

        const payload: AdminPromoCreate = { code: code.trim(), is_active: isActive };
        if (contentId.trim()) payload.content_id = Number(contentId);
        if (campaign.trim()) payload.campaign = campaign.trim();
        if (source.trim()) payload.source = source.trim();
        if (maxUses.trim()) payload.max_uses = Number(maxUses);
        // datetime-local is local wall time; toISOString sends tz-aware UTC (service coerces to naive UTC).
        if (expiresAt) payload.expires_at = new Date(expiresAt).toISOString();

        try {
            await createMut.mutateAsync(payload);
            onDone('Promo code created.');
        } catch (err) {
            setError(adminErrorMessage(err));
        }
    };

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
            <div className="glass-panel w-full max-w-lg max-h-[90vh] overflow-y-auto p-6 animate-slide-up">
                <div className="flex items-center justify-between mb-5">
                    <h2 className="text-lg font-semibold flex items-center gap-2">
                        <Ticket className="w-5 h-5 text-primary-400" />
                        New promo code
                    </h2>
                    <button onClick={onClose} className="btn-icon" aria-label="Close">
                        <X className="w-5 h-5" />
                    </button>
                </div>

                <form onSubmit={handleSubmit} className="space-y-4">
                    <Field label="Code" required>
                        <input
                            className="input w-full font-mono uppercase"
                            maxLength={64}
                            value={code}
                            onChange={(e) => setCode(e.target.value.toUpperCase())}
                            placeholder="SUMMER24"
                            autoFocus
                        />
                        <span className="block text-xs text-dark-500 mt-1">Stored trimmed and upper-cased.</span>
                    </Field>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <Field label="Content ID">
                            <input
                                type="number"
                                min={1}
                                className="input w-full"
                                value={contentId}
                                onChange={(e) => setContentId(e.target.value)}
                                placeholder="Optional target"
                            />
                        </Field>
                        <Field label="Max uses">
                            <input
                                type="number"
                                min={1}
                                className="input w-full"
                                value={maxUses}
                                onChange={(e) => setMaxUses(e.target.value)}
                                placeholder="Unlimited"
                            />
                        </Field>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <Field label="Campaign">
                            <input
                                className="input w-full"
                                maxLength={255}
                                value={campaign}
                                onChange={(e) => setCampaign(e.target.value)}
                            />
                        </Field>
                        <Field label="Source">
                            <input
                                className="input w-full"
                                maxLength={64}
                                value={source}
                                onChange={(e) => setSource(e.target.value)}
                                placeholder="e.g. instagram"
                            />
                        </Field>
                    </div>

                    <Field label="Expires at">
                        <input
                            type="datetime-local"
                            className="input w-full"
                            value={expiresAt}
                            onChange={(e) => setExpiresAt(e.target.value)}
                        />
                    </Field>

                    <label className="flex items-center gap-2.5 cursor-pointer select-none">
                        <input
                            type="checkbox"
                            className="accent-primary-500 w-4 h-4"
                            checked={isActive}
                            onChange={(e) => setIsActive(e.target.checked)}
                        />
                        <span className="text-sm text-dark-200">Active</span>
                    </label>

                    {error && (
                        <div className="rounded-lg border border-red-500/25 bg-red-500/10 px-3 py-2.5 text-sm text-red-300">
                            {error}
                        </div>
                    )}

                    <div className="flex justify-end gap-3 pt-2">
                        <button type="button" onClick={onClose} className="btn-ghost">
                            Cancel
                        </button>
                        <button type="submit" disabled={createMut.isPending} className="btn-primary disabled:opacity-50">
                            {createMut.isPending ? 'Creating…' : 'Create'}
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
