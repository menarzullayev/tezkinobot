/** Small formatting helpers for the admin views. */

/** Format an ISO/naive-UTC datetime string for display; returns '—' on empty/invalid input. */
export const formatDateTime = (value: string | null | undefined): string => {
    if (!value) return '—';
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return value;
    return d.toLocaleString(undefined, {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
    });
};
