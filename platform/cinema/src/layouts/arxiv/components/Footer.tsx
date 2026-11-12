import AppearanceButton from '../../../components/AppearanceButton'
/** The archive's colophon: one hairline row. Nothing decorative. */
export default function Footer() {
    return (
        <footer className="colophon">
            <span>O'zbek tilidagi tarjima kinolar arxivi.</span>
            <nav className="colophon__links" aria-label="Huquqiy">
                <a href="#">Aloqa</a>
                <a href="#">DMCA</a>
                <AppearanceButton className="appearance-btn--link" />
                <span className="mono">© 2026</span>
            </nav>
        </footer>
    )
}
