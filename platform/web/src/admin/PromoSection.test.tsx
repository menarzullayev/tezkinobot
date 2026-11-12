import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import PromoSection from './PromoSection'
import * as adminApi from '../lib/adminApi'

vi.mock('../lib/adminApi', async () => {
    const actual = await vi.importActual<typeof import('../lib/adminApi')>('../lib/adminApi')
    return {
        ...actual,
        useAdminPromos: vi.fn(),
        useTogglePromo: vi.fn(),
    }
})

vi.mock('../lib/store', () => ({
    useAppStore: (sel: (s: { addToast: () => void }) => unknown) => sel({ addToast: vi.fn() }),
}))

vi.mock('./PromoFormModal', () => ({ default: () => null }))
vi.mock('./PromoDetailModal', () => ({ default: () => null }))

const sample = {
    id: 1,
    code: 'REEL01',
    content_id: null,
    campaign: 'launch',
    source: 'ig',
    max_uses: 10,
    uses_count: 2,
    expires_at: null,
    is_active: true,
    created_at: '2026-08-01T00:00:00Z',
    redemption_count: 2,
}

function renderSection() {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    return render(
        <QueryClientProvider client={qc}>
            <PromoSection />
        </QueryClientProvider>,
    )
}

describe('PromoSection', () => {
    const mutateAsync = vi.fn()

    beforeEach(() => {
        mutateAsync.mockReset()
        vi.mocked(adminApi.useTogglePromo).mockReturnValue({
            mutateAsync,
            isPending: false,
        } as never)
    })

    it('renders promo rows', () => {
        vi.mocked(adminApi.useAdminPromos).mockReturnValue({
            data: [sample],
            isLoading: false,
            isError: false,
            error: null,
            refetch: vi.fn(),
            isFetching: false,
        } as never)
        renderSection()
        expect(screen.getByText('REEL01')).toBeInTheDocument()
        expect(screen.getByText('Promo codes')).toBeInTheDocument()
    })

    it('toggles active via mutation', async () => {
        const user = userEvent.setup()
        mutateAsync.mockResolvedValue({ ...sample, is_active: false })
        vi.mocked(adminApi.useAdminPromos).mockReturnValue({
            data: [sample],
            isLoading: false,
            isError: false,
            error: null,
            refetch: vi.fn(),
            isFetching: false,
        } as never)
        renderSection()
        await user.click(screen.getByTitle('Deactivate'))
        await waitFor(() => {
            expect(mutateAsync).toHaveBeenCalledWith({ code: 'REEL01', is_active: false })
        })
    })

    it('shows empty state', () => {
        vi.mocked(adminApi.useAdminPromos).mockReturnValue({
            data: [],
            isLoading: false,
            isError: false,
            error: null,
            refetch: vi.fn(),
            isFetching: false,
        } as never)
        renderSection()
        expect(screen.getByText(/No promo codes yet/i)).toBeInTheDocument()
    })
})
