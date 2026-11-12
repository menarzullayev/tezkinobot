export default function ProfileSubscription() {
    return (
        <section>
            <h1 className="profile-section__title">Obuna</h1>
            <p className="profile-section__lead">Joriy reja va tez orada ochiladigan Premium.</p>
            <div className="profile-card profile-sub-card">
                <div className="profile-sub-tier is-current">
                    <div>
                        <p className="profile-sub-tier__name">Free</p>
                        <p className="profile-sub-tier__desc">Katalog, sevimlilar va davom ettirish — bepul.</p>
                    </div>
                    <span className="profile-badge">Hozirgi</span>
                </div>
                <div className="profile-sub-tier">
                    <div>
                        <p className="profile-sub-tier__name">Premium</p>
                        <p className="profile-sub-tier__desc">Yuqori sifat, reklamasiz va oila imkoniyatlari.</p>
                    </div>
                    <button type="button" className="profile-btn profile-btn--ghost" disabled>
                        Tez orada
                    </button>
                </div>
            </div>
        </section>
    )
}
