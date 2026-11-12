import AppearanceButton from '../../../components/AppearanceButton'

const TelegramIcon = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M21.9 4.3 2.6 11.7c-1 .4-1 1.8.1 2.1l4.9 1.5 1.9 5.7c.3.8 1.3 1 1.9.3l2.6-2.7 4.9 3.6c.7.5 1.6.1 1.8-.7L23 5.5c.2-.9-.5-1.6-1.1-1.2z" />
    </svg>
)
const InstagramIcon = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <rect x="3" y="3" width="18" height="18" rx="5" />
        <circle cx="12" cy="12" r="4" />
        <circle cx="17.5" cy="6.5" r="1.1" fill="currentColor" />
    </svg>
)
const YoutubeIcon = () => (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M23 12s0-3.5-.4-5.1c-.3-1-1-1.7-2-2C18.9 4.5 12 4.5 12 4.5s-6.9 0-8.6.4c-1 .3-1.7 1-2 2C1 8.5 1 12 1 12s0 3.5.4 5.1c.3 1 1 1.7 2 2 1.7.4 8.6.4 8.6.4s6.9 0 8.6-.4c1-.3 1.7-1 2-2C23 15.5 23 12 23 12zM10 15.5v-7l6 3.5z" />
    </svg>
)

/** Site footer — brand blurb, link columns, social. Static (no backend links). */
export default function Footer() {
    return (
        <footer className="footer">
            <div className="content">
                <div className="footer__top">
                    <div className="footer__brand">
                        <div className="footer__word">Tezkino</div>
                        <p>
                            O‘zbek tilida tarjima kinolar, seriallar, anime va multfilmlar. Tez top, darhol
                            tomosha — HD sifatda.
                        </p>
                    </div>
                    <div className="footer__cols">
                        <div className="footer__col">
                            <span className="footer__col-title">Havolalar</span>
                            <a href="#">Aloqa</a>
                            <a href="#">DMCA</a>
                            <a href="#">Mualliflik huquqi</a>
                            <AppearanceButton className="appearance-btn--link" />
                        </div>
                        <div className="footer__col">
                            <span className="footer__col-title">Ijtimoiy</span>
                            <div className="footer__social">
                                <a href="#" aria-label="Telegram">
                                    <TelegramIcon />
                                </a>
                                <a href="#" aria-label="Instagram">
                                    <InstagramIcon />
                                </a>
                                <a href="#" aria-label="YouTube">
                                    <YoutubeIcon />
                                </a>
                            </div>
                        </div>
                    </div>
                </div>
                <div className="footer__copy">© 2026 Tezkino. Barcha huquqlar himoyalangan.</div>
            </div>
        </footer>
    )
}
