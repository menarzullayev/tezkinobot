import { useState, type FormEvent } from 'react'

interface SearchBarProps {
    initialValue?: string
    placeholder?: string
    compact?: boolean
    onSubmit: (query: string) => void
}

const SearchIcon = () => (
    <svg
        className="search__icon"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
    >
        <circle cx="11" cy="11" r="7" />
        <path d="m21 21-4.3-4.3" />
    </svg>
)

/** Rounded search input. Submits on Enter or the button. */
export default function SearchBar({
    initialValue = '',
    placeholder = "Film, serial yoki multfilm qidiring",
    compact = false,
    onSubmit,
}: SearchBarProps) {
    const [value, setValue] = useState(initialValue)

    const handleSubmit = (e: FormEvent) => {
        e.preventDefault()
        onSubmit(value.trim())
    }

    return (
        <form
            className={`search${compact ? ' search--compact' : ''}`}
            role="search"
            onSubmit={handleSubmit}
        >
            <SearchIcon />
            <input
                type="search"
                value={value}
                placeholder={placeholder}
                aria-label="Qidiruv"
                onChange={(e) => setValue(e.target.value)}
            />
            <button type="submit" className="search__submit">
                Qidirish
            </button>
        </form>
    )
}
