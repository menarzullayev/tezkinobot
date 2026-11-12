import { openAppearancePicker } from '../lib/appearance'

/**
 * The one entry point every layout puts in its top bar (and footer). It only opens the shared picker
 * (`AppearancePicker`, mounted once in App) through a window event, so layouts never import the picker.
 * Layouts style it through `.appearance-btn` inside their own scoped CSS.
 */
export default function AppearanceButton({ className = '', label = "Ko'rinish" }: { className?: string; label?: string }) {
    return (
        <button
            type="button"
            className={`appearance-btn ${className}`.trim()}
            onClick={openAppearancePicker}
            aria-haspopup="dialog"
            title={label}
        >
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
                <circle cx="12" cy="12" r="9" />
                <path d="M12 3v18M3 12h18" opacity=".45" />
                <circle cx="12" cy="12" r="3.2" fill="currentColor" stroke="none" />
            </svg>
            <span className="appearance-btn__label">{label}</span>
        </button>
    )
}
