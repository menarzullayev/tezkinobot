import { useState, type FormEvent } from 'react'
import {
    activateProfile,
    createProfile,
    patchProfile,
    removeProfile,
    useProfiles,
    type ViewerProfile,
} from '../../../../lib/profiles'
import { syncLibraryForActiveProfile } from '../../../../lib/useServerSync'

export default function ProfileMembers() {
    const data = useProfiles()
    const [name, setName] = useState('')
    const [color, setColor] = useState('#c96442')
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState<string | null>(null)
    const [editing, setEditing] = useState<ViewerProfile | null>(null)

    const items = data?.items ?? []
    const colors = data?.colors ?? ['#c96442', '#2a6f6a', '#3d5a80', '#8a3f28']
    const atLimit = items.length >= (data?.max_profiles ?? 5)

    const onActivate = async (id: number) => {
        setBusy(true)
        setError(null)
        try {
            await activateProfile(id)
            await syncLibraryForActiveProfile()
        } catch {
            setError('Profilni faollashtirib bo‘lmadi.')
        } finally {
            setBusy(false)
        }
    }

    const onCreate = async (e: FormEvent) => {
        e.preventDefault()
        if (!name.trim() || atLimit) return
        setBusy(true)
        setError(null)
        try {
            await createProfile({ name: name.trim(), color })
            setName('')
        } catch (err: unknown) {
            const code = (err as { response?: { data?: { detail?: { error?: string } } } })?.response?.data?.detail
                ?.error
            setError(
                code === 'profile_limit'
                    ? 'Maksimal 5 ta profil.'
                    : code === 'name_taken'
                      ? 'Bu nom band.'
                      : 'Profil yaratilmadi.',
            )
        } finally {
            setBusy(false)
        }
    }

    const onSaveEdit = async (e: FormEvent) => {
        e.preventDefault()
        if (!editing) return
        setBusy(true)
        setError(null)
        try {
            await patchProfile(editing.id, { name: editing.name, color: editing.color })
            setEditing(null)
        } catch {
            setError('Saqlash muvaffaqiyatsiz.')
        } finally {
            setBusy(false)
        }
    }

    const onDelete = async (id: number) => {
        if (!confirm('Bu profilni o‘chirasizmi? Sevimlilar va davom shu profil uchun ham o‘chadi.')) return
        setBusy(true)
        setError(null)
        try {
            await removeProfile(id)
            await syncLibraryForActiveProfile()
        } catch {
            setError('Oxirgi profilni o‘chirib bo‘lmaydi yoki xato yuz berdi.')
        } finally {
            setBusy(false)
        }
    }

    return (
        <section>
            <h1 className="profile-section__title">Profillar</h1>
            <p className="profile-section__lead">
                Oiladagi har bir kishi uchun alohida nomli profil. Sevimlilar va davom ettirish shu profilga
                bog‘lanadi.
            </p>

            <div className="profile-card">
                <div className="profile-grid">
                    {items.map((p) => (
                        <div
                            key={p.id}
                            className={`profile-member${p.is_active ? ' is-active' : ''}`}
                            role="button"
                            tabIndex={0}
                            onClick={() => void onActivate(p.id)}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter' || e.key === ' ') {
                                    e.preventDefault()
                                    void onActivate(p.id)
                                }
                            }}
                        >
                            <div className="profile-member__face" style={{ background: p.color }}>
                                {p.name.slice(0, 1).toUpperCase()}
                            </div>
                            <div className="profile-member__name">{p.name}</div>
                            {p.is_active && <div className="profile-member__active">Hozir faol</div>}
                            <div className="profile-member__actions" onClick={(e) => e.stopPropagation()}>
                                <button type="button" onClick={() => setEditing(p)} disabled={busy}>
                                    Tahrir
                                </button>
                                <button type="button" onClick={() => void onDelete(p.id)} disabled={busy || items.length <= 1}>
                                    O‘chirish
                                </button>
                            </div>
                        </div>
                    ))}
                </div>

                {editing && (
                    <form className="profile-form" onSubmit={onSaveEdit}>
                        <label>
                            Nom
                            <input
                                type="text"
                                value={editing.name}
                                maxLength={64}
                                onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                            />
                        </label>
                        <div className="profile-colors" role="listbox" aria-label="Rang">
                            {colors.map((c) => (
                                <button
                                    key={c}
                                    type="button"
                                    className={`profile-color${editing.color === c ? ' is-selected' : ''}`}
                                    style={{ background: c }}
                                    aria-label={c}
                                    onClick={() => setEditing({ ...editing, color: c })}
                                />
                            ))}
                        </div>
                        <div style={{ display: 'flex', gap: '0.5rem' }}>
                            <button type="submit" className="profile-btn profile-btn--primary" disabled={busy}>
                                Saqlash
                            </button>
                            <button
                                type="button"
                                className="profile-btn profile-btn--ghost"
                                onClick={() => setEditing(null)}
                            >
                                Bekor
                            </button>
                        </div>
                    </form>
                )}

                {!atLimit && !editing && (
                    <form className="profile-form" onSubmit={onCreate}>
                        <label>
                            Yangi profil nomi
                            <input
                                type="text"
                                value={name}
                                maxLength={64}
                                placeholder="Masalan: Bolalar"
                                onChange={(e) => setName(e.target.value)}
                            />
                        </label>
                        <div className="profile-colors" role="listbox" aria-label="Rang">
                            {colors.map((c) => (
                                <button
                                    key={c}
                                    type="button"
                                    className={`profile-color${color === c ? ' is-selected' : ''}`}
                                    style={{ background: c }}
                                    aria-label={c}
                                    onClick={() => setColor(c)}
                                />
                            ))}
                        </div>
                        <button type="submit" className="profile-btn profile-btn--primary" disabled={busy || !name.trim()}>
                            Profil qo‘shish
                        </button>
                    </form>
                )}
                {error && (
                    <p className="profile-error" role="alert">
                        {error}
                    </p>
                )}
            </div>
        </section>
    )
}
