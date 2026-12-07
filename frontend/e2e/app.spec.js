import { test, expect } from '@playwright/test'
import { navigate, openApp, symbols } from './fixtures.js'

test('overview lists five stocks, uses returned latest values, dates, coverage and charts', async ({ page }) => {
  await openApp(page)
  for (const symbol of symbols) await expect(page.getByRole('button', { name: new RegExp(symbol) }).first()).toBeVisible()
  await page.getByRole('button', { name: /TCS/ }).first().click()
  await expect(page.getByText('₹107.25').first()).toBeVisible()
  await expect(page.getByText('04 Dec 2026').first()).toBeVisible()
  await expect(page.getByText('Recent stored data').first()).toBeVisible()
  await expect(page.getByRole('img', { name: /persisted daily close/i })).toBeVisible()
  await expect(page.getByText('No approved model').first()).toBeVisible()
})

test('stock explorer range and indicator controls render real indicator charts and stock switching', async ({ page }) => {
  await openApp(page)
  await navigate(page, 'Stock Explorer')
  await expect(page.getByRole('heading', { name: 'Stock Explorer' })).toBeVisible()
  await expect(page.getByRole('img', { name: /persisted daily close/i })).toBeVisible()
  await page.getByRole('button', { name: '1M' }).click()
  await page.getByLabel('RSI (14)').check()
  await page.getByLabel('MACD', { exact: true }).check()
  await page.getByLabel('Volume MA').check()
  await expect(page.getByRole('img', { name: /RSI 14/ })).toBeVisible()
  await expect(page.getByRole('img', { name: /MACD/ })).toBeVisible()
  await navigate(page, 'Overview')
  await page.getByRole('button', { name: /INFY/ }).first().click()
  await expect(page.locator('.topbar .selected-symbol')).toHaveText('INFY')
})

test('watchlist add, duplicate prevention, removal and browser persistence', async ({ page }) => {
  await openApp(page)
  await page.evaluate(() => localStorage.setItem('stockiq.watchlist', '[]'))
  await page.reload()
  await navigate(page, 'Watchlist')
  await expect(page.getByText('Your watchlist is empty')).toBeVisible()
  await page.getByRole('button', { name: '+ TCS' }).click()
  await expect(page.getByText('Your symbols · 1')).toBeVisible()
  await expect(page.getByText('No approved model')).toBeVisible()
  await expect(page.getByRole('button', { name: '+ TCS' })).toHaveCount(0)
  await page.reload()
  await navigate(page, 'Watchlist')
  await expect(page.getByText('Your symbols · 1')).toBeVisible()
  await page.getByRole('button', { name: 'Remove' }).click()
  await expect(page.getByText('Your watchlist is empty')).toBeVisible()
})

test('AI assistance explains returned values, indicators and model limitations without chatbot claims', async ({ page }) => {
  await openApp(page)
  await page.getByRole('button', { name: /TCS/ }).first().click()
  await navigate(page, 'AI Assistance')
  await expect(page.getByText('Based on returned persisted observations')).toBeVisible()
  await expect(page.getByText('₹107.25 · 04 Dec 2026')).toBeVisible()
  await expect(page.getByText('NO LLM CONNECTED')).toBeVisible()
  await expect(page.getByText(/No chatbot or investment recommendation is connected/)).toBeVisible()
  await expect(page.getByText('Unavailable for this stock')).toBeVisible()
})

test('profile identifies the local unauthenticated workspace without fake sign-in', async ({ page }) => {
  await openApp(page)
  await navigate(page, 'Profile')
  await expect(page.getByRole('heading', { name: 'Profile' })).toBeVisible()
  await expect(page.getByText(/does not have sign-in or authenticated user accounts/)).toBeVisible()
  await expect(page.getByText('Not connected')).toBeVisible()
  await expect(page.getByRole('button', { name: /sign in|log in/i })).toHaveCount(0)
})

test('settings themes persist after refresh and navigation', async ({ page }) => {
  await openApp(page)
  await navigate(page, 'Settings')
  await page.getByRole('button', { name: 'Light theme' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await navigate(page, 'Overview')
  await navigate(page, 'Settings')
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
})

test('loading feedback appears while API requests are pending and stock switching settles on the newest selection', async ({ page }) => {
  await openApp(page, { delayPath: '/stocks/RELIANCE/history' })
  await expect(page.getByRole('status').first()).toContainText('Loading requested date range')
  await navigate(page, 'Stock Explorer')
  await expect(page.getByRole('heading', { name: 'Stock Explorer' })).toBeVisible()
  await navigate(page, 'Overview')
  await page.getByRole('button', { name: /TCS/ }).first().click()
  await expect(page.locator('.topbar .selected-symbol')).toHaveText('TCS')
  await expect(page.getByRole('img', { name: /TCS persisted daily close/i })).toBeVisible({ timeout: 12_000 })
})

test('API request timeout is presented as an explicit retryable failure', async ({ page }) => {
  await openApp(page, { delayPath: '/stocks/RELIANCE/history', delayMs: 16_000 })
  await expect(page.getByRole('alert').first()).toContainText('StockIQ API request timed out', { timeout: 20_000 })
})

test('forecast generation uses POST while prediction retrieval remains a safe GET contract', async ({ page }) => {
  const predictionMethods = []
  page.on('request', (request) => {
    if (new URL(request.url()).pathname.endsWith('/api/v1/stocks/RELIANCE/prediction')) predictionMethods.push(request.method())
  })
  await openApp(page)
  await expect.poll(() => predictionMethods).toContain('POST')
  expect(predictionMethods).not.toContain('GET')
})

for (const viewport of [{ name: 'desktop', width: 1440, height: 900 }, { name: 'tablet', width: 768, height: 1024 }, { name: 'mobile', width: 390, height: 844 }]) {
  test(`responsive layout ${viewport.name} ${viewport.width}x${viewport.height}`, async ({ page }) => {
    await page.setViewportSize({ width: viewport.width, height: viewport.height })
    await openApp(page)
    if (viewport.width < 900) {
      await page.getByRole('button', { name: 'Open navigation' }).click()
      await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible()
      await navigate(page, 'Stock Explorer')
    }
    await expect(page.getByRole('img', { name: /persisted daily close/i })).toBeVisible()
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
    expect(overflow).toBe(false)
    await expect(page.getByRole('button', { name: '1M' })).toBeVisible()
    await expect(page.getByRole('button', { name: '1M' })).toHaveCSS('pointer-events', 'auto')
  })
}

test('empty history, loading state, unavailable model, HTTP and network failures are explicit', async ({ page }) => {
  await openApp(page, { empty: true, missingOptional: true })
  await expect(page.getByText('No persisted candles are available in this range.').first()).toBeVisible()
  await navigate(page, 'Stock Explorer')
  await expect(page.getByText(/No approved active model is registered/).first()).toBeVisible()
  await openApp(page, { status: 500, statusPath: '/stocks/TCS' })
  await page.getByRole('button', { name: /TCS/ }).first().click()
  await expect(page.getByRole('alert').first()).toContainText('Test service unavailable')
  await openApp(page, { networkFailure: true })
  await expect(page.getByText(/API could not be reached/).first()).toBeVisible()
  await openApp(page, { malformedPath: '/stocks/RELIANCE' })
  await expect(page.getByText(/API returned an unreadable response/).first()).toBeVisible()
})
