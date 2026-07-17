/**
 * Admin panel route (/admin). Gated by an ADMIN_TOKEN entry (sessionStorage), independent of the
 * user JWT. Renders two sections — Catalog and Promo codes — over the /api/admin/* endpoints.
 *
 * A rejected token mid-session (401/403 on any admin call) bounces back to the entry screen via the
 * adminApi auth-error handler, so the operator is never stuck on a raw error.
 */
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Film, LogOut, ShieldCheck, Ticket, ArrowLeft, Info, Flag } from 'lucide-react';
import { clearAdminToken, getAdminToken, setAdminAuthErrorHandler } from '../lib/adminApi';
import AdminLogin from './AdminLogin';
import CatalogSection from './CatalogSection';
import PromoSection from './PromoSection';
import ComplaintsSection from './ComplaintsSection';
import Toasts from '../components/Toasts';

type Tab = 'catalog' | 'promo' | 'complaints';

export default function AdminPanel() {
    const [authed, setAuthed] = useState<boolean>(() => !!getAdminToken());
    const [tab, setTab] = useState<Tab>('catalog');
    const [rejected, setRejected] = useState(false);

    // Bounce back to the entry screen if any admin call is rejected mid-session.
    useEffect(() => {
        setAdminAuthErrorHandler(() => {
            if (getAdminToken()) {
                clearAdminToken();
                setAuthed(false);
                setRejected(true);
            }
        });
        return () => setAdminAuthErrorHandler(null);
    }, []);

    const handleLogout = useCallback(() => {
        clearAdminToken();
        setAuthed(false);
        setRejected(false);
    }, []);

    if (!authed) {
        return (
            <>
                {rejected && (
                    <div className="fixed top-4 left-1/2 -translate-x-1/2 z-[70] rounded-lg border border-red-500/25 bg-red-500/10 px-4 py-2.5 text-sm text-red-300 shadow-xl">
                        Session token was rejected — please re-enter it.
                    </div>
                )}
                <AdminLogin
                    onAuth={() => {
                        setRejected(false);
                        setAuthed(true);
                    }}
                />
            </>
        );
    }

    return (
        <div className="min-h-screen bg-dark-950">
            <header className="sticky top-0 z-40 border-b border-white/[0.06] bg-dark-950/85 backdrop-blur-md">
                <div className="max-w-6xl mx-auto px-4 sm:px-6 py-3 flex items-center justify-between gap-4">
                    <div className="flex items-center gap-3">
                        <div className="w-9 h-9 rounded-xl bg-primary-500/15 border border-primary-500/30 flex items-center justify-center">
                            <ShieldCheck className="w-5 h-5 text-primary-400" />
                        </div>
                        <div>
                            <h1 className="font-display text-lg font-bold text-dark-50 leading-tight">Admin panel</h1>
                            <p className="text-xs text-dark-500 leading-tight">Single-operator token · per-admin identity is future work</p>
                        </div>
                    </div>
                    <div className="flex items-center gap-2">
                        <Link to="/" className="btn-ghost hidden sm:inline-flex items-center gap-2">
                            <ArrowLeft className="w-4 h-4" />
                            Library
                        </Link>
                        <button onClick={handleLogout} className="btn-secondary flex items-center gap-2">
                            <LogOut className="w-4 h-4" />
                            Sign out
                        </button>
                    </div>
                </div>
            </header>

            <main className="max-w-6xl mx-auto px-4 sm:px-6 py-6">
                <nav className="flex items-center gap-1 mb-6 border-b border-white/[0.06]">
                    <TabButton active={tab === 'catalog'} onClick={() => setTab('catalog')} icon={<Film className="w-4 h-4" />}>
                        Catalog
                    </TabButton>
                    <TabButton active={tab === 'promo'} onClick={() => setTab('promo')} icon={<Ticket className="w-4 h-4" />}>
                        Promo codes
                    </TabButton>
                    <TabButton active={tab === 'complaints'} onClick={() => setTab('complaints')} icon={<Flag className="w-4 h-4" />}>
                        Complaints
                    </TabButton>
                </nav>

                {tab === 'catalog' && <CatalogSection />}
                {tab === 'promo' && <PromoSection />}
                {tab === 'complaints' && <ComplaintsSection />}

                <div className="mt-8 flex items-start gap-2 text-xs text-dark-500 border-t border-white/[0.06] pt-4">
                    <Info className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>Access-policy classification is not available here — it depends on the catalog ↔ PublicTitle reconciliation (coming with ADR-012).</span>
                </div>
            </main>

            <Toasts />
        </div>
    );
}

function TabButton({
    active,
    onClick,
    icon,
    children,
}: {
    active: boolean;
    onClick: () => void;
    icon: React.ReactNode;
    children: React.ReactNode;
}) {
    return (
        <button
            onClick={onClick}
            className={`flex items-center gap-2 px-4 py-2.5 text-sm font-medium border-b-2 -mb-px transition-colors ${
                active
                    ? 'border-primary-500 text-dark-50'
                    : 'border-transparent text-dark-400 hover:text-dark-200'
            }`}
        >
            {icon}
            {children}
        </button>
    );
}
