import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import AdminLogin from './AdminLogin'
import * as adminApi from '../lib/adminApi'

vi.mock('../lib/adminApi', async () => {
    const actual = await vi.importActual<typeof import('../lib/adminApi')>('../lib/adminApi')
    return {
        ...actual,
        probeAdminToken: vi.fn(),
        setAdminToken: vi.fn(),
    }
})

function renderLogin(onAuth = vi.fn()) {
    return {
        onAuth,
        ...render(
            <MemoryRouter>
                <AdminLogin onAuth={onAuth} />
            </MemoryRouter>,
        ),
    }
}

describe('AdminLogin', () => {
    beforeEach(() => {
        vi.mocked(adminApi.probeAdminToken).mockReset()
        vi.mocked(adminApi.setAdminToken).mockReset()
    })

    it('keeps Enter disabled when token is empty', () => {
        renderLogin()
        expect(screen.getByRole('button', { name: /^Enter$/i })).toBeDisabled()
    })

    it('shows auth error copy on 401', async () => {
        const user = userEvent.setup()
        vi.mocked(adminApi.probeAdminToken).mockRejectedValue({ response: { status: 401 } })
        renderLogin()

        await user.type(screen.getByPlaceholderText(/ADMIN_TOKEN/i), 'wrong')
        await user.click(screen.getByRole('button', { name: /^Enter$/i }))

        expect(await screen.findByText(/Not authorized/i)).toBeInTheDocument()
        expect(adminApi.setAdminToken).not.toHaveBeenCalled()
    })

    it('commits token and calls onAuth on success', async () => {
        const user = userEvent.setup()
        vi.mocked(adminApi.probeAdminToken).mockResolvedValue(undefined)
        const { onAuth } = renderLogin()

        await user.type(screen.getByPlaceholderText(/ADMIN_TOKEN/i), 'good-token')
        await user.click(screen.getByRole('button', { name: /^Enter$/i }))

        await waitFor(() => {
            expect(adminApi.probeAdminToken).toHaveBeenCalledWith('good-token')
            expect(adminApi.setAdminToken).toHaveBeenCalledWith('good-token')
            expect(onAuth).toHaveBeenCalled()
        })
    })
})
