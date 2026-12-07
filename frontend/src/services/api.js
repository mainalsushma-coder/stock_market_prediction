const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
const API_TIMEOUT_MS = 15_000

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

function errorMessage(detail, status) {
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') {
    return detail.reason || detail.message || detail.code || `Request failed (${status})`
  }
  return `Request failed (${status})`
}

async function requestJson(path, { signal, method = 'GET' } = {}) {
  let response
  try {
    const timeoutSignal = AbortSignal.timeout(API_TIMEOUT_MS)
    const requestSignal = signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal
    response = await fetch(`${API_BASE_URL}${path}`, { method, signal: requestSignal, headers: { Accept: 'application/json' } })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    if (error.name === 'TimeoutError') throw new ApiError('StockIQ API request timed out. Please retry.')
    throw new ApiError('StockIQ API could not be reached. Check the backend connection.')
  }
  let payload
  try {
    payload = await response.json()
  } catch {
    if (response.ok) throw new ApiError('StockIQ API returned an unreadable response.')
    payload = null
  }
  if (!response.ok) {
    throw new ApiError(errorMessage(payload?.detail, response.status), { status: response.status, detail: payload?.detail })
  }
  return payload
}

function queryString(values) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, value)
  }
  const result = params.toString()
  return result ? `?${result}` : ''
}

const getJson = (path, options) => requestJson(path, options)
const stockPath = (symbol) => `/api/v1/stocks/${encodeURIComponent(symbol)}`

export const getHealth = ({ signal } = {}) => getJson('/api/v1/health', { signal })
export const getStocks = ({ signal } = {}) => getJson('/api/v1/stocks', { signal })
export const searchStocks = (query = '', { signal } = {}) =>
  getJson(`/api/v1/stocks/search${queryString({ query })}`, { signal })
export const getStockInfo = (symbol, { signal } = {}) => getJson(stockPath(symbol), { signal })
export const getStockHistory = (symbol, { fromDate, toDate, signal } = {}) =>
  getJson(`${stockPath(symbol)}/history${queryString({ from_date: fromDate, to_date: toDate })}`, { signal })
export const getStockDataStatus = (symbol, { signal } = {}) => getJson(`${stockPath(symbol)}/data-status`, { signal })
export const getStoredPrediction = (symbol, { signal } = {}) => getJson(`${stockPath(symbol)}/prediction`, { signal })
export const generatePrediction = (symbol, { signal } = {}) => requestJson(`${stockPath(symbol)}/prediction`, { method: 'POST', signal })
export const getIndicators = (symbol, { fromDate, toDate, signal } = {}) =>
  getJson(`${stockPath(symbol)}/indicators${queryString({ from_date: fromDate, to_date: toDate })}`, { signal })
export const getStockPerformance = (symbol, { modelVersion, signal } = {}) =>
  getJson(`${stockPath(symbol)}/performance${queryString({ model_version: modelVersion })}`, { signal })
export const getGlobalPerformance = ({ modelVersion, signal } = {}) =>
  getJson(`/api/v1/performance${queryString({ model_version: modelVersion })}`, { signal })
export const getStockPredictionHistory = (symbol, { limit = 50, signal } = {}) =>
  getJson(`${stockPath(symbol)}/predictions/history${queryString({ limit })}`, { signal })
export const getPredictionHistory = (symbol, { limit = 50, signal } = {}) =>
  getJson(`/api/v1/predictions/history${queryString({ symbol, limit })}`, { signal })
