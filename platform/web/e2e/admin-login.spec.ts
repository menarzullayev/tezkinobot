import { test, expect } from '@playwright/test'

test.describe('Admin login gate', () => {
    test('shows token entry and rejects a bad token', async ({ page }) => {
        await page.route('**/api/admin/catalog**', async (route) => {
            await route.fulfill({
                status: 401,
                contentType: 'application/json',
                body: JSON.stringify({ detail: 'Unauthorized' }),
            })
        })

        await page.goto('/admin')
        await expect(page.getByRole('heading', { name: /Admin panel/i })).toBeVisible()
        await expect(page.getByPlaceholder(/ADMIN_TOKEN/i)).toBeVisible()

        await page.getByPlaceholder(/ADMIN_TOKEN/i).fill('wrong-token')
        await page.getByRole('button', { name: /^Enter$/i }).click()
        await expect(page.getByText(/Not authorized/i)).toBeVisible()
    })
})
