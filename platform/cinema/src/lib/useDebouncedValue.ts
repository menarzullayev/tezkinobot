import { useEffect, useState } from 'react'

/**
 * Debounce a rapidly-changing value (e.g. a text filter input) so we don't
 * refetch on every keystroke. Returns the latest value after `delay` ms of quiet.
 */
export function useDebouncedValue<T>(value: T, delay = 350): T {
    const [debounced, setDebounced] = useState(value)
    useEffect(() => {
        const timer = setTimeout(() => setDebounced(value), delay)
        return () => clearTimeout(timer)
    }, [value, delay])
    return debounced
}
