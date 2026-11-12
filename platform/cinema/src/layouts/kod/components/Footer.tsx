import AppearanceButton from '../../../components/AppearanceButton'
/** Bottom plate — the small print stamped under a ticket. Static; no backend links. */
export default function Footer() {
    return (
        <footer className="plate">
            <div className="plate__inner">
                <div className="plate__left">
                    <span className="plate__mark">TEZKINO</span>
                    <p className="plate__note">
                        O‘zbek tilida tarjima kinolar, seriallar va multfilmlar. Kod bilan keling — bilet
                        shu yerda ochiladi.
                    </p>
                </div>
                <div className="plate__links">
                    <a href="#">Aloqa</a>
                    <a href="#">DMCA</a>
                    <a href="#">Mualliflik huquqi</a>
                    <AppearanceButton className="appearance-btn--link" />
                </div>
            </div>
            <div className="plate__copy">© 2026 Tezkino</div>
        </footer>
    )
}
