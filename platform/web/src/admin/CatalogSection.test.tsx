import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import CatalogSection from './CatalogSection'
import * as adminApi from '../lib/adminApi'

vi.mock('../lib/adminApi', async () => {
    const actual = await vi.importActual<typeof import('../lib/adminApi')>('../lib/adminApi')
    return {
        ...actual,
        useAdminCatalog: vi.fn(),
        useSetPublished: vi.fn(),
        useDeleteCatalog: vi.fn(),
    }
})

vi.mock('../lib/store', () => ({
    useAppStore: (sel: (s: { addToast: () => void }) => unknown) => sel({ addToast: vi.fn() }),
}))

vi.mock('./CatalogFormModal', () => ({ default: () => null }))
vi.mock('./ConfirmDialog', () => ({ default: () => null }))

const sample = {
    id: 1,
    content_type: 'movie',
    numeric_id: 100,
    custom_code: null,
    title: 'Test Film',
    description: null,
    file_type: null,
    rating: 8,
    views_count: 0,
    genre: 'Drama',
    release_year: 2024,
    country: null,
    thumbnail_file_id: null,
    language: 'uz',
    is_published: true,
}

function renderSection() {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    return render(
        <QueryClientProvider client={qc}>
            <CatalogSection />
        </QueryClientProvider>,
    )
}

describe('CatalogSection', () => {
    const mutateAsync = vi.fn()

    beforeEach(() => {
        mutateAsync.mockReset()
        vi.mocked(adminApi.useSetPublished).mockReturnValue({
            mutateAsync,
            isPending: false,
        } as never)
        vi.mocked(adminApi.useDeleteCatalog).mockReturnValue({
            mutateAsync: vi.fn(),
            isPending: false,
        } as never)
    })

    it('renders catalog rows from the query', () => {
        vi.mocked(adminApi.useAdminCatalog).mockReturnValue({
            data: [sample],
            isLoading: false,
            isError: false,
            error: null,
            refetch: vi.fn(),
            isFetching: false,
        } as never)

        renderSection()
        expect(screen.getByText('Test Film')).toBeInTheDocument()
        expect(screen.getByText('Catalog')).toBeInTheDocument()
        expect(screen.getByRole('button', { name: /New content/i })).toBeInTheDocument()
    })

    it('toggles publish via mutation', async () => {
        const user = userEvent.setup()
        mutateAsync.mockResolvedValue({ ...sample, is_published: false })
        vi.mocked(adminApi.useAdminCatalog).mockReturnValue({
            data: [sample],
            isLoading: false,
            isError: false,
            error: null,
            refetch: vi.fn(),
            isFetching: false,
        } as never)

        renderSection()
        await user.click(screen.getByTitle('Unpublish'))
        await waitFor(() => {
            expect(mutateAsync).toHaveBeenCalledWith({ id: 1, published: false })
        })
    })

    it('shows empty state', () => {
        vi.mocked(adminApi.useAdminCatalog).mockReturnValue({
            data: [],
            isLoading: false,
            isError: false,
            error: null,
            refetch: vi.fn(),
            isFetching: false,
        } as never)
        renderSection()
        expect(screen.getByText(/No content yet/i)).toBeInTheDocument()
    })
})
