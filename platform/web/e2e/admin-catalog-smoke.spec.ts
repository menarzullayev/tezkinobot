import { test, expect } from '@playwright/test'

const catalogItem = {
    id: 1,
    content_type: 'movie',
    numeric_id: 42,
    custom_code: null,
    title: 'E2E Film',
    description: null,
    file_type: null,
    rating: 9,
    views_count: 0,
    genre: 'Action',
    release_year: 2026,
    country: null,
    thumbnail_file_id: null,
    language: 'uz',
    is_published: true,
}

test.describe('Admin catalog smoke', () => {
    test('after a valid token, Catalog tab lists content', async ({ page }) => {
        await page.route('**/api/admin/**', async (route) => {
            const url = route.request().url()
            const auth = route.request().headers()['authorization'] || ''
            if (!auth.includes('Bearer good-token')) {
                await route.fulfill({
                    status: 401,
                    contentType: 'application/json',
                    body: JSON.stringify({ detail: 'Unauthorized' }),
                })
                return
            }
            if (url.includes('/admin/catalog') && route.request().method() === 'GET') {
                await route.fulfill({
                    status: 200,
                    contentType: 'application/json',
                    body: JSON.stringify([catalogItem]),
                })
                return
            }
            if (url.includes('/admin/promo')) {
                await route.fulfill({
                    status: 200,
                    contentType: 'application/json',
                    body: JSON.stringify([]),
                })
                return
            }
            if (url.includes('/admin/complaints')) {
                await route.fulfill({
                    status: 200,
                    contentType: 'application/json',
                    body: JSON.stringify([]),
                })
                return
            }
            await route.fulfill({ status: 200, contentType: 'application/json', body: '{}' })
        })

        await page.goto('/admin')
        await page.getByPlaceholder(/ADMIN_TOKEN/i).fill('good-token')
        await page.getByRole('button', { name: /^Enter$/i }).click()

        await expect(page.getByRole('heading', { name: /^Catalog$/i })).toBeVisible()
        await expect(page.getByText('E2E Film')).toBeVisible()
        await expect(page.getByRole('button', { name: /New content/i })).toBeVisible()
    })
})
