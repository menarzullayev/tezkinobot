import AppearanceButton from '../../../components/AppearanceButton'

/** Site footer — one hairline, a wordmark, the legal links. Static (no backend links). */
export default function Footer() {
    return (
        <footer className="footer">
            <div className="footer__inner">
                <div className="footer__word">Tezkino</div>
                <nav className="footer__links" aria-label="Havolalar">
                    <a href="#">Aloqa</a>
                    <a href="#">DMCA</a>
                    <a href="#">Mualliflik huquqi</a>
                    <AppearanceButton className="appearance-btn--link" />
                </nav>
                <div className="footer__copy">© 2026 Tezkino</div>
            </div>
        </footer>
    )
}
