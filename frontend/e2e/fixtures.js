import { expect } from '@playwright/test'

export const symbols = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK']
const companies = {
  RELIANCE: 'Reliance Industries Limited', TCS: 'Tata Consultancy Services Limited',
  INFY: 'Infosys Limited', HDFCBANK: 'HDFC Bank Limited', ICICIBANK: 'ICICI Bank Limited',
}

export function stockInfo(symbol, overrides = {}) {
  const modelAvailable = symbol === 'RELIANCE'
  return {
    symbol, company_name: companies[symbol], exchange: 'NSE', instrument_key: `NSE_EQ|${symbol}`,
    model_available: modelAvailable, availability_status: 'available', availability_reason: null,
    latest_close: symbol === 'TCS' ? 3890.5 : 2500.25, latest_candle_date: '2026-12-04',
    historical_data_available: true, historical_candle_count: 3,
    prediction_available: modelAvailable, active_model_version: modelAvailable ? 'legacy' : null,
    data_freshness: 'recent', ...overrides,
  }
}

export const candles = [
  { date: '2026-12-02', open: 100, high: 105, low: 98, close: 101, volume: 1000 },
  { date: '2026-12-03', open: 101, high: 108, low: 100, close: 104, volume: 1200 },
  { date: '2026-12-04', open: 104, high: 110, low: 103, close: 107.25, volume: 1500 },
]
const indicatorRows = candles.map((item, index) => ({
  date: item.date, rsi: 55 + index, macd_line: 1 + index, macd_signal: 0.5 + index,
  macd_histogram: 0.5, bollinger_middle: 103, bollinger_upper: 110, bollinger_lower: 96,
  volume_moving_average: 1100, relative_volume: 1.2,
}))

export async function installApiMocks(page, behavior = {}) {
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const parts = url.pathname.split('/').filter(Boolean)
    if (behavior.networkFailure) return route.abort('failed')
    if (behavior.malformedPath && url.pathname.includes(behavior.malformedPath)) {
      return route.fulfill({ status: 200, contentType: 'application/json', body: '{malformed' })
    }
    if (behavior.delayPath && url.pathname.includes(behavior.delayPath)) await new Promise((resolve) => setTimeout(resolve, behavior.delayMs || 1200))
    if (behavior.status && url.pathname.includes(behavior.statusPath || '/stocks/TCS')) {
      return route.fulfill({ status: behavior.status, contentType: 'application/json', body: JSON.stringify({ detail: 'Test service unavailable' }) })
    }
    if (url.pathname.endsWith('/health')) return route.fulfill({ json: { status: 'healthy' } })
    if (url.pathname.endsWith('/stocks')) return route.fulfill({ json: symbols.map((symbol) => stockInfo(symbol)) })
    if (url.pathname.endsWith('/search')) {
      const query = (url.searchParams.get('query') || '').toUpperCase()
      return route.fulfill({ json: symbols.filter((symbol) => symbol.includes(query)).map((symbol) => stockInfo(symbol)) })
    }
    const symbol = parts[3]
    if (!symbols.includes(symbol)) return route.fulfill({ status: 404, json: { detail: `Unsupported stock symbol: ${symbol}` } })
    if (parts.length === 4) return route.fulfill({ json: stockInfo(symbol, behavior.missingOptional ? { latest_close: null, active_model_version: null } : {}) })
    if (parts.includes('data-status')) return route.fulfill({ json: {
      symbol, latest_close: behavior.empty ? null : 107.25, latest_candle_date: behavior.empty ? null : '2026-12-04',
      total_candle_count: behavior.empty ? 0 : 3, historical_coverage_start: behavior.empty ? null : '2026-12-02',
      historical_coverage_end: behavior.empty ? null : '2026-12-04', historical_data_available: !behavior.empty,
      data_freshness: behavior.empty ? 'unavailable' : 'recent', data_source_type: 'persisted_historical_candles',
      live_quote_available: false,
    } })
    if (parts.includes('history')) return route.fulfill({ json: { symbol, from_date: '2026-09-01', to_date: '2026-12-07', count: behavior.empty ? 0 : 3, candles: behavior.empty ? [] : candles } })
    if (parts.includes('indicators')) return route.fulfill({ json: behavior.empty ? [] : indicatorRows })
    if (parts.includes('prediction') && parts.includes('history')) return route.fulfill({ json: [] })
    if (parts.includes('prediction')) return route.fulfill({ status: 503, json: { detail: { code: 'model_unavailable', symbol, reason: 'No approved active model is registered for this stock' } } })
    if (parts.includes('performance')) return route.fulfill({ json: { count: 0, mae: null, rmse: null, mean_absolute_percentage_error: null, directional_accuracy: null, direction_count: 0, pending_count: 0, by_stock: {}, by_model_version: {}, performance_type: 'realized_reconciled' } })
    return route.fulfill({ json: [] })
  })
}

export async function openApp(page, behavior) {
  await installApiMocks(page, behavior)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'StockIQ overview' })).toBeVisible()
}

export async function navigate(page, label) {
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: label }).click()
}
