/** Generic confirm dialog for admin destructive actions. */
import { X, AlertTriangle } from 'lucide-react';

interface Props {
    title: string;
    message: React.ReactNode;
    confirmLabel: string;
    danger?: boolean;
    busy?: boolean;
    onConfirm: () => void;
    onClose: () => void;
}

export default function ConfirmDialog({ title, message, confirmLabel, danger, busy, onConfirm, onClose }: Props) {
    return (
        <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
            <div className="glass-panel w-full max-w-sm p-6 animate-slide-up">
                <div className="flex items-center justify-between mb-4">
                    <h2 className={`text-lg font-semibold flex items-center gap-2 ${danger ? 'text-red-400' : 'text-dark-50'}`}>
                        <AlertTriangle className="w-5 h-5" />
                        {title}
                    </h2>
                    <button onClick={onClose} className="btn-icon" aria-label="Close">
                        <X className="w-5 h-5" />
                    </button>
                </div>

                <div className="text-sm text-dark-300 mb-6 leading-relaxed">{message}</div>

                <div className="flex justify-end gap-3">
                    <button onClick={onClose} className="btn-ghost">
                        Cancel
                    </button>
                    <button
                        onClick={onConfirm}
                        disabled={busy}
                        className={`px-4 py-2 rounded-lg font-medium transition-colors disabled:opacity-50 ${
                            danger ? 'bg-red-600 hover:bg-red-700 text-white' : 'btn-primary'
                        }`}
                    >
                        {busy ? 'Working…' : confirmLabel}
                    </button>
                </div>
            </div>
        </div>
    );
}
