/**
 * Admin token-entry screen. Validates the entered ADMIN_TOKEN against a real admin endpoint
 * before committing it to sessionStorage, so a wrong token gets an immediate, clear message.
 */
import { useState } from 'react';
import { ShieldCheck, KeyRound, ArrowLeft } from 'lucide-react';
import { Link } from 'react-router-dom';
import { adminErrorMessage, isAuthError, probeAdminToken, setAdminToken } from '../lib/adminApi';

export default function AdminLogin({ onAuth }: { onAuth: () => void }) {
    const [token, setToken] = useState('');
    const [error, setError] = useState<string | null>(null);
    const [checking, setChecking] = useState(false);

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        const value = token.trim();
        if (!value) return;
        setChecking(true);
        setError(null);
        try {
            await probeAdminToken(value);
            setAdminToken(value);
            onAuth();
        } catch (err) {
            if (isAuthError(err)) {
                setError('Not authorized — the admin token is missing or incorrect.');
            } else {
                setError(adminErrorMessage(err));
            }
        } finally {
            setChecking(false);
        }
    };

    return (
        <div className="min-h-screen flex items-center justify-center p-4 relative overflow-hidden bg-dark-950">
            <div className="pointer-events-none absolute inset-0">
                <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_50%_0%,rgba(201,162,39,0.1),transparent_55%)]" />
                <div className="absolute inset-0 bg-[linear-gradient(180deg,#0a0a0b_0%,#141416_50%,#0a0a0b_100%)]" />
            </div>

            <div className="relative z-10 w-full max-w-md animate-scale-in">
                <div className="mb-8 text-center">
                    <div className="w-16 h-16 mx-auto mb-4 rounded-2xl bg-primary-500/15 border border-primary-500/30 flex items-center justify-center">
                        <ShieldCheck className="w-8 h-8 text-primary-400" />
                    </div>
                    <h1 className="font-display text-3xl font-bold tracking-tight text-dark-50">Admin panel</h1>
                    <p className="mt-2 text-sm text-dark-400">Enter the admin token to manage the catalog and promo codes.</p>
                </div>

                <div className="glass-panel p-7 space-y-5">
                    <form onSubmit={handleSubmit} className="space-y-4">
                        <div>
                            <label className="block text-xs font-medium text-dark-300 mb-1.5 uppercase tracking-wider">
                                Admin token
                            </label>
                            <div className="relative">
                                <KeyRound className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-dark-500" />
                                <input
                                    type="password"
                                    autoComplete="off"
                                    autoFocus
                                    value={token}
                                    onChange={(e) => setToken(e.target.value)}
                                    placeholder="Paste ADMIN_TOKEN"
                                    className="input w-full pl-10 font-mono"
                                />
                            </div>
                        </div>

                        <button
                            type="submit"
                            disabled={!token.trim() || checking}
                            className="btn-primary w-full py-3 disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                            {checking ? (
                                <span className="flex items-center justify-center gap-2">
                                    <span className="w-4 h-4 border-2 border-dark-950/30 border-t-dark-950 rounded-full animate-spin" />
                                    Verifying…
                                </span>
                            ) : (
                                'Enter'
                            )}
                        </button>

                        {error && (
                            <div className="rounded-lg border border-red-500/25 bg-red-500/10 px-3 py-2.5 text-sm text-red-300">
                                {error}
                            </div>
                        )}
                    </form>

                    <p className="text-xs text-dark-500 leading-relaxed border-t border-white/[0.06] pt-4">
                        This is a single-operator token — there is no per-admin identity yet (future work). The token is
                        kept only in this tab's session storage and cleared when the tab closes.
                    </p>
                </div>

                <div className="mt-6 text-center">
                    <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-dark-400 hover:text-dark-200 transition-colors">
                        <ArrowLeft className="w-4 h-4" />
                        Back to library
                    </Link>
                </div>
            </div>
        </div>
    );
}
