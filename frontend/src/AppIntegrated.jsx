import { useEffect, useMemo, useState } from 'react'
import './AppIntegrated.css'
import {
  generatePrediction, getHealth, getIndicators, getStockDataStatus, getStockHistory,
  getStockInfo, getStockPerformance, getStockPredictionHistory, getStocks, searchStocks,
} from './services/api.js'

const NAV_ITEMS = [['Overview', '◉'], ['Stock Explorer', '⌕'], ['Watchlist', '☆'], ['AI Assistance', '✦'], ['Profile', '○'], ['Settings', '⚙']]
const RANGES = [['1M', 30], ['3M', 90], ['6M', 180], ['1Y', 365]]
const INDICATORS = [['bollinger', 'Bollinger Bands'], ['rsi', 'RSI (14)'], ['macd', 'MACD'], ['volume', 'Volume MA'], ['relativeVolume', 'Relative volume']]
const INR = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 })
const NUMBER = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const dateLabel = (value) => value ? new Intl.DateTimeFormat('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }).format(new Date(`${value}T00:00:00`)) : '—'
const presentNumber = (value) => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value))
const money = (value) => presentNumber(value) ? INR.format(Number(value)) : '—'
const percent = (value) => presentNumber(value) ? `${Number(value) > 0 ? '+' : ''}${NUMBER.format(Number(value))}%` : '—'
const isoDate = (value) => `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(value.getDate()).padStart(2, '0')}`
const todayIso = () => isoDate(new Date())
const rangeStart = (days) => { const date = new Date(); date.setDate(date.getDate() - days); return isoDate(date) }
const safeReadList = () => {
  try { const stored = JSON.parse(localStorage.getItem('stockiq.watchlist') || '[]'); return Array.isArray(stored) ? [...new Set(stored.filter((item) => typeof item === 'string').map((item) => item.toUpperCase()))] : [] } catch { return [] }
}
const safeReadTheme = () => { try { return localStorage.getItem('stockiq.theme') === 'light' ? 'light' : 'dark' } catch { return 'dark' } }

function Icon({ children, className = '' }) { return <span aria-hidden="true" className={`icon ${className}`}>{children}</span> }
function Sidebar({ page, onNavigate, mobileOpen, onClose }) {
  return <>
    {mobileOpen && <button aria-label="Close navigation" className="mobile-scrim" onClick={onClose} type="button" />}
    <aside className={`sidebar${mobileOpen ? ' sidebar-open' : ''}`}>
      <a className="brand" href="#overview" onClick={(event) => { event.preventDefault(); onNavigate('Overview') }}><span className="brand-mark">S</span><span>Stock<span className="brand-accent">IQ</span></span></a>
      <div className="side-label">ANALYTICS</div>
      <nav aria-label="Main navigation" className="side-nav">{NAV_ITEMS.map(([label, icon]) => <button aria-current={page === label ? 'page' : undefined} className={`nav-link${page === label ? ' active' : ''}`} key={label} onClick={() => { onNavigate(label); onClose() }} type="button"><Icon>{icon}</Icon><span>{label}</span></button>)}</nav>
      <div className="sidebar-note"><span className="status-dot" /> Historical analytics<br /><small>Experimental forecasts</small></div>
      <div className="sidebar-bottom"><div className="avatar">IQ</div><div><strong>Local workspace</strong><small>No account connected</small></div></div>
    </aside>
  </>
}
function Availability({ available, label }) { return <span className={`badge ${available ? 'badge-good' : 'badge-muted'}`}>{label || (available ? 'Prediction available' : 'No approved model')}</span> }
function Freshness({ value }) {
  const labels = { recent: 'Recent stored data', stale: 'Stored data may be stale', unavailable: 'No stored candles', unknown: 'Date needs review' }
  return <span className={`freshness freshness-${value || 'unknown'}`}><i />{labels[value] || 'Freshness unavailable'}</span>
}
function StockSearch({ symbol, onSelect, backendStatus, mobileOpen, onMenu }) {
  const [query, setQuery] = useState(''); const [matches, setMatches] = useState([]); const [error, setError] = useState('')
  useEffect(() => {
    if (!query.trim()) return undefined
    const controller = new AbortController()
    const timer = window.setTimeout(() => searchStocks(query, { signal: controller.signal }).then((items) => { setMatches(items); setError(items.length ? '' : 'No registered stock matches that search.') }).catch((failure) => { if (failure.name !== 'AbortError') setError(failure.message) }), 180)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [query])
  function select(item) { onSelect(item.symbol); setQuery(''); setMatches([]); setError('') }
  return <header className="topbar">
    <button aria-expanded={mobileOpen} aria-label="Open navigation" className="mobile-menu" onClick={onMenu} type="button">☰</button>
    <div className="search-wrap"><form className="search-box" onSubmit={(event) => { event.preventDefault(); if (matches[0]) select(matches[0]) }} role="search"><Icon>⌕</Icon><input aria-label="Search registered NSE stocks" autoComplete="off" onChange={(event) => { setQuery(event.target.value); setMatches([]); setError('') }} placeholder="Search symbol or company" value={query} />{query && <button aria-label="Clear search" className="clear-search" onClick={() => { setQuery(''); setMatches([]); setError('') }} type="button">×</button>}</form>
      {query && <div className="search-results" role="listbox">{matches.map((item) => <button key={item.symbol} onClick={() => select(item)} role="option" type="button"><span className="stock-mark">{item.symbol.slice(0, 1)}</span><span><strong>{item.symbol}</strong><small>{item.company_name}</small></span><Availability available={item.prediction_available} /></button>)}{!matches.length && <p>{error || 'Searching registered stocks…'}</p>}</div>}
    </div><div className="top-actions"><span className={`connection ${backendStatus}`}><i /> API {backendStatus}</span><span className="selected-symbol">{symbol}</span></div>
  </header>
}
function Panel({ title, subtitle, action, className = '', children }) { return <section className={`panel ${className}`}><div className="panel-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</section> }
function Metric({ label, value, detail, kind = '' }) { return <article className="metric-card"><span className="metric-label">{label}</span><strong className={`metric-value ${kind}`}>{value}</strong>{detail && <small>{detail}</small>}</article> }
function Empty({ children }) { return <div className="empty-state">{children}</div> }
function Loading({ label = 'Loading persisted stock data…' }) { return <div className="loading-state" role="status"><span className="spinner" />{label}</div> }
function ErrorBox({ children, onRetry }) { return <div className="error-banner" role="alert"><span>{children}</span>{onRetry && <button className="text-button" onClick={onRetry} type="button">Retry</button>}</div> }

function buildLine(rows, key, width, height, min, max, left = 54, right = 12, top = 12, bottom = 22) {
  const innerW = width - left - right; const innerH = height - top - bottom; const span = max - min || 1
  let path = ''; let drawing = false
  rows.forEach((row, index) => {
    const value = Number(row[key])
    if (row[key] === null || row[key] === undefined || !Number.isFinite(value)) { drawing = false; return }
    const x = left + (index / Math.max(rows.length - 1, 1)) * innerW; const y = top + ((max - value) / span) * innerH
    path += `${drawing ? ' L' : ' M'}${x.toFixed(1)} ${y.toFixed(1)}`; drawing = true
  })
  return path.trim()
}
function Chart({ title, rows, series, empty = 'Not enough persisted observations for this chart.' }) {
  const width = 820; const height = 250
  const values = rows.flatMap((row) => series.map((item) => row[item.key])).filter((value) => value !== null && value !== undefined && Number.isFinite(Number(value))).map(Number)
  if (!rows.length || !values.length) return <div className="chart-empty">{empty}</div>
  let min = Math.min(...values); let max = Math.max(...values); const padding = (max - min || Math.abs(max) * 0.04 || 1) * 0.12; min -= padding; max += padding
  return <div className="chart-area"><div className="chart-legend">{series.map((item) => <span key={item.key}><i style={{ '--series': item.color }} />{item.label}</span>)}</div>
    <div className="chart-scroll"><svg aria-label={title} className="data-chart" preserveAspectRatio="none" role="img" viewBox={`0 0 ${width} ${height}`}>
      {[12, 84, 156, 228].map((y) => <line key={y} x1="54" x2="808" y1={y} y2={y} className="chart-gridline" />)}
      {[0, 1, 2, 3].map((index) => <text key={index} x="0" y={16 + index * 72} className="chart-axis-label">{NUMBER.format(max - ((max - min) * index / 3))}</text>)}
      {series.map((item) => <path key={item.key} className="chart-series" d={buildLine(rows, item.key, width, height, min, max)} style={{ '--series': item.color }}><title>{item.label}</title></path>)}
    </svg></div><div className="chart-dates"><span>{dateLabel(rows[0].date)}</span><span>{dateLabel(rows.at(-1).date)}</span></div>
  </div>
}

function IndicatorCharts({ candles, indicators, selected, symbol }) {
  const indicatorByDate = useMemo(() => new Map((indicators || []).map((row) => [row.date, row])), [indicators])
  const prices = candles.map((row) => {
    const point = indicatorByDate.get(row.date) || {}
    return { date: row.date, close: row.close, bb_upper: selected.bollinger ? point.bollinger_upper : null, bb_middle: selected.bollinger ? point.bollinger_middle : null, bb_lower: selected.bollinger ? point.bollinger_lower : null }
  })
  const rsiRows = indicators.map((row) => ({ date: row.date, rsi: selected.rsi ? row.rsi : null }))
  const macdRows = indicators.map((row) => ({ date: row.date, macd: selected.macd ? row.macd_line : null, signal: selected.macd ? row.macd_signal : null, histogram: selected.macd ? row.macd_histogram : null }))
  const volumeByDate = new Map(candles.map((row) => [row.date, row.volume]))
  const volumeRows = indicators.map((row) => ({ date: row.date, volume: selected.volume ? volumeByDate.get(row.date) : null, average: selected.volume ? row.volume_moving_average : null }))
  const relativeRows = indicators.map((row) => ({ date: row.date, relative: selected.relativeVolume ? row.relative_volume : null }))
  return <div className="indicator-charts">
    <Chart title={`${symbol} persisted daily close and Bollinger bands`} rows={prices} series={[
      { key: 'close', label: 'Persisted close (₹)', color: '#7357d8' },
      ...(selected.bollinger ? [{ key: 'bb_upper', label: 'Bollinger upper', color: '#db9d50' }, { key: 'bb_middle', label: 'Bollinger middle', color: '#6b9db0' }, { key: 'bb_lower', label: 'Bollinger lower', color: '#db9d50' }] : []),
    ]} empty="No persisted candles are available in this range." />
    {selected.rsi && <Chart title={`${symbol} RSI 14`} rows={rsiRows} series={[{ key: 'rsi', label: 'RSI (14)', color: '#cc6ba8' }]} />}
    {selected.macd && <Chart title={`${symbol} MACD`} rows={macdRows} series={[{ key: 'macd', label: 'MACD line', color: '#397bc4' }, { key: 'signal', label: 'Signal line', color: '#d28a45' }, { key: 'histogram', label: 'Histogram', color: '#64a884' }]} />}
    {selected.volume && <Chart title={`${symbol} volume`} rows={volumeRows} series={[{ key: 'volume', label: 'Persisted volume (shares)', color: '#50977e' }, { key: 'average', label: 'Volume moving average', color: '#d28a45' }]} />}
    {selected.relativeVolume && <Chart title={`${symbol} relative volume`} rows={relativeRows} series={[{ key: 'relative', label: 'Relative volume (×)', color: '#ce8058' }]} />}
  </div>
}

function PredictionCard({ info, prediction, error }) {
  if (!info?.prediction_available) return <div className="model-unavailable"><Availability available={false} /><p>No approved active model is registered for this stock. No forecast is shown.</p></div>
  if (error) return <div className="model-unavailable"><Availability available={false} label="Model response unavailable" /><p>{error.message || 'The prediction endpoint did not return a forecast.'}</p></div>
  if (!prediction) return <Empty>Prediction is not available for this stock yet.</Empty>
  return <div className="prediction-content"><div className="prediction-price"><span>Model estimate · next observed session</span><strong>{money(prediction.predicted_next_close)}</strong><small>{prediction.target_market_date ? `Target session ${dateLabel(prediction.target_market_date)}` : 'Target session is not yet resolved'}</small></div>
    <div className="prediction-facts"><div><span>Model version</span><strong>{prediction.model_version || info.active_model_version || 'Legacy'}</strong></div><div><span>Generated</span><strong>{dateLabel(prediction.prediction_date || prediction.as_of_date)}</strong></div><div><span>Forecast change</span><strong>{percent(prediction.predicted_change_percent)}</strong></div></div>
    <p className="disclosure">Experimental model estimate based on stored history. This is not a live quote or investment recommendation.</p>
  </div>
}
function RealizedPerformance({ performance, prediction, info }) {
  const versions = performance?.by_model_version || {}; const entries = Object.entries(versions)
  if (!entries.length || !performance?.count) return <Empty>No reconciled predictions are available for realized performance.</Empty>
  const activeVersion = prediction?.model_version || info?.active_model_version
  return <div className="performance-content"><div className="realized-label">REALIZED · RECONCILED PREDICTIONS ONLY</div>
    {entries.map(([version, metrics]) => <div className={`version-performance${version === activeVersion ? ' current-version' : ''}`} key={version}><div className="version-heading"><strong>{version}</strong>{version === activeVersion && <span>Selected model</span>}<small>{metrics.count} outcomes</small></div><div className="metric-inline"><span>MAE</span><strong>{metrics.mae == null ? '—' : money(metrics.mae)}</strong><span>RMSE</span><strong>{metrics.rmse == null ? '—' : money(metrics.rmse)}</strong></div></div>)}
    <p className="disclosure">Offline validation scores are separate and are not included in these realized metrics.</p>
  </div>
}
function PredictionTable({ predictions }) {
  if (!predictions?.length) return <Empty>No predictions have been saved for this stock.</Empty>
  return <div className="table-scroll"><table><thead><tr><th>As of</th><th>Model</th><th>Predicted</th><th>Actual</th><th>Outcome</th></tr></thead><tbody>{predictions.map((item) => <tr key={item.id}><td>{dateLabel(item.as_of_date)}</td><td>{item.model_version || 'Legacy'}</td><td>{money(item.predicted_close)}</td><td>{item.reconciliation_status === 'reconciled' && item.actual_close != null ? money(item.actual_close) : '—'}</td><td><span className={`status-text ${item.reconciliation_status === 'reconciled' ? 'status-success' : ''}`}>{item.reconciliation_status === 'reconciled' ? 'Reconciled' : item.reconciliation_status.replaceAll('_', ' ')}</span></td></tr>)}</tbody></table></div>
}
function MarketStatus({ status }) {
  if (!status) return <Empty>Market-data status is unavailable.</Empty>
  return <div className="status-grid"><div><span>Persisted candles</span><strong>{NUMBER.format(status.total_candle_count)}</strong></div><div><span>Historical coverage</span><strong>{status.historical_coverage_start ? `${dateLabel(status.historical_coverage_start)} — ${dateLabel(status.historical_coverage_end)}` : 'No stored history'}</strong></div><div><span>Latest persisted candle</span><strong>{dateLabel(status.latest_candle_date)}</strong></div><div><span>Last update attempt</span><strong>{status.last_update_status ? `${status.last_update_status} · ${dateLabel(status.last_update_attempt_at?.slice(0, 10))}` : 'No update recorded'}</strong></div><div><span>Last successful update</span><strong>{dateLabel(status.last_successful_update_at?.slice(0, 10))}</strong></div><div><span>Data freshness</span><Freshness value={status.data_freshness} /></div>{status.error_summary && <div className="status-error"><span>Sanitized update note</span><strong>{status.error_summary}</strong></div>}<p className="data-disclosure">Values describe persisted historical candles. StockIQ does not receive live quotes here.</p></div>
}
function RangeControl({ value, onChange }) { return <div aria-label="Historical chart date range" className="range-control" role="group">{RANGES.map(([label]) => <button aria-pressed={value === label} className={value === label ? 'selected' : ''} key={label} onClick={() => onChange(label)} type="button">{label}</button>)}</div> }
function AnalyticsChart({ data, symbol, range, onRangeChange, selectedIndicators, onToggleIndicator, loading }) {
  const history = data?.history?.value; const indicators = data?.indicators?.value || []
  return <Panel className="analytics-panel" title={`${symbol} · historical analytics`} subtitle="Persisted daily candles · indicator warm-up values remain blank" action={<RangeControl onChange={onRangeChange} value={range} />}>
    {loading ? <Loading label="Loading requested date range…" /> : data?.history?.error ? <ErrorBox>{data.history.error.message}</ErrorBox> : <><div className="indicator-controls">{INDICATORS.map(([key, label]) => <label key={key}><input checked={selectedIndicators[key]} onChange={() => onToggleIndicator(key)} type="checkbox" />{label}</label>)}</div>{data?.indicators?.error && <ErrorBox>{data.indicators.error.message}</ErrorBox>}<IndicatorCharts candles={history?.candles || []} indicators={indicators} selected={selectedIndicators} symbol={symbol} /><div className="chart-footnote">Close and volume values are persisted historical observations. Indicator nulls during warm-up are omitted, never converted to zero.</div></>}
  </Panel>
}
function StockCards({ stocks, selected, onSelect }) {
  if (!stocks.length) return <Empty>Registered stocks could not be loaded.</Empty>
  return <div className="stock-grid">{stocks.map((stock) => <button aria-pressed={stock.symbol === selected} className={`stock-tile${stock.symbol === selected ? ' selected' : ''}`} key={stock.symbol} onClick={() => onSelect(stock.symbol)} type="button"><span className="tile-top"><span className="stock-symbol">{stock.symbol}</span><Availability available={stock.prediction_available} /></span><strong className="tile-price">{money(stock.latest_close)}</strong><span className="tile-company">{stock.company_name}</span><span className="tile-date">Stored through {dateLabel(stock.latest_candle_date)}</span></button>)}</div>
}

function OverviewPage({ stocks, symbol, onSelect, data, loading, error, onRetry, children }) {
  const info = data?.info?.value; const candles = data?.history?.value?.candles || []; const latest = candles.at(-1); const previous = candles.at(-2)
  const dailyChange = latest && previous && Number(previous.close) !== 0 ? ((latest.close - previous.close) / previous.close) * 100 : null
  return <div className="page-content"><div className="page-heading"><div><div className="eyebrow">MARKET ANALYTICS <span>·</span> NSE EQUITIES</div><h1>StockIQ overview</h1><p>Historical market context and clearly labelled model estimates.</p></div><span className="exchange-tag">NSE · India</span></div>
    <div className="overview-toolbar"><div><strong>Registered stocks</strong><span>Choose a stock to update every panel</span></div><span className="coverage-caption">{stocks.length} supported symbols</span></div><StockCards onSelect={onSelect} selected={symbol} stocks={stocks} />
    {loading && <Loading label={`Loading ${symbol} analytics…`} />}{error && <ErrorBox onRetry={onRetry}>{error}</ErrorBox>}
    {!loading && info && <><div className="selected-stock-head"><div><span className="eyebrow">SELECTED STOCK</span><h2>{info.company_name} <small>{info.symbol}</small></h2></div><Freshness value={data?.status?.value?.data_freshness || info.data_freshness} /></div>
      <div className="metric-grid"><Metric detail={`Persisted candle · ${dateLabel(latest?.date || info.latest_candle_date)}`} label="Latest persisted close" value={money(latest?.close ?? info.latest_close)} /><Metric detail="Calculated from last two stored closes" label="Daily close change" value={percent(dailyChange)} kind={dailyChange > 0 ? 'positive' : dailyChange < 0 ? 'negative' : ''} /><Metric detail={data?.status?.value?.historical_coverage_start ? `${dateLabel(data.status.value.historical_coverage_start)} — ${dateLabel(data.status.value.historical_coverage_end)}` : 'No persisted candles'} label="Historical coverage" value={NUMBER.format(data?.status?.value?.total_candle_count ?? info.historical_candle_count ?? 0)} /><Metric detail={info.active_model_version ? `Version ${info.active_model_version}` : 'No approved model'} label="Prediction availability" value={info.prediction_available ? 'Available' : 'Unavailable'} /></div>
      <div className="info-row"><span>Latest stored candle: <strong>{dateLabel(latest?.date || info.latest_candle_date)}</strong></span><span>Data freshness: <Freshness value={data?.status?.value?.data_freshness || info.data_freshness} /></span><span>Market quote: <strong>Not provided by this service</strong></span></div>{data?.status?.error && <ErrorBox>{data.status.error.message}</ErrorBox>}{children}
    </>}{!loading && !info && !error && <Empty>Stock details are not available.</Empty>}
  </div>
}
function ExplorerPage({ symbol, data, loading, error, onRetry, children }) {
  const info = data?.info?.value
  return <div className="page-content"><div className="page-heading"><div><div className="eyebrow">RESEARCH</div><h1>Stock Explorer</h1><p>Historical prices, technical indicators, model availability and outcomes.</p></div>{info && <Availability available={info.prediction_available} />}</div>
    {loading && <Loading label={`Loading ${symbol} explorer…`} />}{error && <ErrorBox onRetry={onRetry}>{error}</ErrorBox>}
    {!loading && info && <><section className="explorer-hero"><div><span className="eyebrow">{info.exchange} · {info.symbol}</span><h2>{info.company_name}</h2><p>Instrument status: {info.availability_status}{info.availability_reason ? ` · ${info.availability_reason}` : ''}</p></div><div className="explorer-price"><span>Latest persisted close</span><strong>{money(info.latest_close)}</strong><small>{dateLabel(info.latest_candle_date)}</small></div></section>
      <div className="metadata-strip"><div><span>Historical candles</span><strong>{NUMBER.format(info.historical_candle_count || 0)}</strong></div><div><span>Prediction</span><strong>{info.prediction_available ? 'Available' : 'Unavailable'}</strong></div><div><span>Active model version</span><strong>{info.active_model_version || 'None'}</strong></div><div><span>Data freshness</span><Freshness value={data?.status?.value?.data_freshness || info.data_freshness} /></div></div>
      {(data?.history?.error || data?.status?.error) && <ErrorBox onRetry={onRetry}>{data.history.error?.message || data.status.error?.message}</ErrorBox>}{children}
      <div className="explorer-columns"><Panel title="Prediction estimate" subtitle="Generated model output · not a live price"><PredictionCard error={data?.prediction?.error} info={info} prediction={data?.prediction?.value} /></Panel><Panel title="Realized performance" subtitle="Outcome metrics use reconciled predictions only"><RealizedPerformance info={info} performance={data?.performance?.value} prediction={data?.prediction?.value} /></Panel></div>
      <Panel className="spaced-panel" title="Market-data status" subtitle="Stored historical data and update attempts"><MarketStatus status={data?.status?.value} /></Panel><Panel className="spaced-panel" title="Prediction history" subtitle="Actual values appear only after reconciliation"><PredictionTable predictions={data?.predictionHistory?.value} /></Panel>
    </>}
  </div>
}
function WatchlistPage({ stocks, symbols, onSelect, onToggle }) {
  const selected = new Set(symbols); const entries = stocks.filter((stock) => selected.has(stock.symbol))
  return <div className="page-content"><div className="page-heading"><div><div className="eyebrow">LOCAL PREFERENCE</div><h1>Watchlist</h1><p>Saved only in this browser. It is not connected to an authenticated account.</p></div><span className="local-tag">BROWSER-LOCAL</span></div>
    <Panel title={`Your symbols · ${entries.length}`} subtitle="Latest persisted stock metadata from the registry">{!entries.length ? <div className="watchlist-empty"><span className="empty-star">☆</span><h3>Your watchlist is empty</h3><p>Add any registered stock. Your selection stays on this browser.</p><div className="add-stock-buttons">{stocks.map((stock) => <button key={stock.symbol} onClick={() => onToggle(stock.symbol)} type="button">+ {stock.symbol}</button>)}</div></div> : <div className="table-scroll"><table><thead><tr><th>Stock</th><th>Latest persisted close</th><th>Candle date</th><th>Prediction</th><th>Action</th></tr></thead><tbody>{entries.map((stock) => <tr key={stock.symbol}><td><button className="table-stock-link" onClick={() => onSelect(stock.symbol)} type="button"><strong>{stock.symbol}</strong><small>{stock.company_name}</small></button></td><td>{money(stock.latest_close)}</td><td>{dateLabel(stock.latest_candle_date)}</td><td><Availability available={stock.prediction_available} /></td><td><button className="remove-button" onClick={() => onToggle(stock.symbol)} type="button">Remove</button></td></tr>)}</tbody></table></div>}</Panel>
    {!!entries.length && <Panel className="spaced-panel" title="Add a registered stock" subtitle="Only supported symbols can be saved locally"><div className="add-stock-buttons">{stocks.filter((stock) => !selected.has(stock.symbol)).map((stock) => <button key={stock.symbol} onClick={() => onToggle(stock.symbol)} type="button">+ {stock.symbol}</button>)}</div></Panel>}
  </div>
}
function AssistancePage({ data, symbol }) {
  const info = data?.info?.value; const candles = data?.history?.value?.candles || []; const first = candles[0]; const latest = candles.at(-1)
  const move = first && latest && Number(first.close) ? ((latest.close - first.close) / first.close) * 100 : null; const perf = data?.performance?.value
  return <div className="page-content"><div className="page-heading"><div><div className="eyebrow">TRANSPARENT ANALYTICS</div><h1>AI Assistance</h1><p>Data-driven explanations from StockIQ API responses. No chatbot or investment recommendation is connected.</p></div><span className="local-tag">NO LLM CONNECTED</span></div>
    {!info ? <Empty>Select a registered stock to view its data summary.</Empty> : <><Panel title={`${info.company_name} · data-driven summary`} subtitle={`${symbol} · Based on returned persisted observations`}><div className="summary-list"><div><span>Latest stored close</span><strong>{money(latest?.close ?? info.latest_close)}{latest && ` · ${dateLabel(latest.date)}`}</strong></div><div><span>Selected history period</span><strong>{first && latest ? `${dateLabel(first.date)} — ${dateLabel(latest.date)}` : 'No candle observations returned'}</strong></div><div><span>Close movement across returned period</span><strong>{move == null ? 'Not enough valid closes' : percent(move)}</strong></div><div><span>Prediction model</span><strong>{info.prediction_available ? `${info.active_model_version || data?.prediction?.value?.model_version || 'Available'}` : 'Unavailable for this stock'}</strong></div></div></Panel>
      <div className="explorer-columns spaced-panel"><Panel title="How to read the indicators" subtitle="Calculated from persisted OHLCV candles"><div className="education-list"><p><strong>RSI (14):</strong> Wilder-smoothed recent gains and losses. Warm-up dates are blank.</p><p><strong>MACD:</strong> EMA(12) minus EMA(26), with an EMA(9) signal line and histogram.</p><p><strong>Bollinger Bands:</strong> 20-observation mean and two population standard deviations by default.</p><p><strong>Volume average and relative volume:</strong> 20-observation average; relative volume compares the latest observation with that average.</p></div></Panel>
      <Panel title="Prediction and model limits" subtitle="Forecast output is distinct from measured performance"><div className="education-list"><p>Model availability comes from an approved active stock-specific version or the RELIANCE legacy compatibility path.</p><p>Offline validation compares historical held-out observations. Realized MAE and RMSE use only forecasts reconciled to persisted target candles.</p><p>MAE is mean absolute prediction error. RMSE penalizes larger errors more strongly. Neither metric guarantees future accuracy.</p><p>{perf?.count ? `${perf.count} reconciled outcomes currently contribute to this stock's realized report.` : 'No reconciled outcomes are currently available for this stock.'}</p></div></Panel></div>
    </>}
  </div>
}
function ProfilePage({ theme, watchlistCount }) {
  return <div className="page-content"><div className="page-heading"><div><div className="eyebrow">LOCAL WORKSPACE</div><h1>Profile</h1><p>This application does not have sign-in or authenticated user accounts.</p></div></div><Panel title="Browser session" subtitle="Local preferences only"><div className="summary-list"><div><span>Account</span><strong>Not connected</strong></div><div><span>Theme preference</span><strong>{theme === 'dark' ? 'Dark' : 'Light'}</strong></div><div><span>Browser-local watchlist</span><strong>{watchlistCount} symbols · stored on this device</strong></div></div></Panel><p className="privacy-note">No personal information is collected or stored by this profile screen.</p></div>
}
function SettingsPage({ theme, onThemeChange }) {
  return <div className="page-content"><div className="page-heading"><div><div className="eyebrow">PREFERENCES</div><h1>Settings</h1><p>Visual preferences are stored locally in this browser.</p></div></div><Panel title="Appearance" subtitle="Applies across every StockIQ page"><div className="theme-options"><button aria-pressed={theme === 'light'} className={theme === 'light' ? 'theme-choice active' : 'theme-choice'} onClick={() => onThemeChange('light')} type="button"><span className="theme-preview preview-light" />Light theme</button><button aria-pressed={theme === 'dark'} className={theme === 'dark' ? 'theme-choice active' : 'theme-choice'} onClick={() => onThemeChange('dark')} type="button"><span className="theme-preview preview-dark" />Dark theme</button></div><p className="privacy-note">Preference key: <code>stockiq.theme</code>. No account sync is available.</p></Panel></div>
}

function App() {
  const [page, setPage] = useState('Overview'); const [symbol, setSymbol] = useState('RELIANCE')
  const [stocks, setStocks] = useState([]); const [stockListError, setStockListError] = useState(''); const [backendStatus, setBackendStatus] = useState('checking')
  const [snapshot, setSnapshot] = useState(null); const [loading, setLoading] = useState(true); const [historyLoading, setHistoryLoading] = useState(true); const [loadError, setLoadError] = useState('')
  const [range, setRange] = useState('3M'); const [refresh, setRefresh] = useState(0); const [mobileOpen, setMobileOpen] = useState(false)
  const [theme, setTheme] = useState(safeReadTheme); const [watchlist, setWatchlist] = useState(safeReadList)
  const [visibleIndicators, setVisibleIndicators] = useState({ bollinger: true, rsi: false, macd: false, volume: false, relativeVolume: false })

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('stockiq.theme', theme) } catch { /* browser storage may be unavailable */ }
  }, [theme])
  useEffect(() => {
    try { localStorage.setItem('stockiq.watchlist', JSON.stringify(watchlist)) } catch { /* browser storage may be unavailable */ }
  }, [watchlist])
  useEffect(() => {
    const controller = new AbortController()
    getStocks({ signal: controller.signal }).then((items) => {
      setStocks(items); setStockListError(''); setWatchlist((current) => current.filter((item) => items.some((stock) => stock.symbol === item)))
      setSymbol((current) => items.length && !items.some((stock) => stock.symbol === current) ? items[0].symbol : current)
    }).catch((error) => { if (error.name !== 'AbortError') setStockListError(error.message) })
    getHealth({ signal: controller.signal }).then((result) => setBackendStatus(result.status === 'healthy' ? 'connected' : 'disconnected')).catch((error) => { if (error.name !== 'AbortError') setBackendStatus('disconnected') })
    return () => controller.abort()
  }, [])
  useEffect(() => {
    const controller = new AbortController(); let mounted = true
    const capture = async (promise) => {
      try { return { value: await promise } } catch (error) { return error.name === 'AbortError' ? { aborted: true } : { error } }
    }
    async function load() {
      setLoading(true); setLoadError(''); setSnapshot({ symbol })
      const [info, status, performance, predictionHistory] = await Promise.all([
        capture(getStockInfo(symbol, { signal: controller.signal })), capture(getStockDataStatus(symbol, { signal: controller.signal })),
        capture(getStockPerformance(symbol, { signal: controller.signal })), capture(getStockPredictionHistory(symbol, { signal: controller.signal })),
      ])
      if (!mounted || controller.signal.aborted) return
      const prediction = info.value?.prediction_available ? await capture(generatePrediction(symbol, { signal: controller.signal })) : { unavailable: true }
      if (!mounted || controller.signal.aborted) return
      if (info.error) setLoadError(info.error.message)
      setSnapshot((current) => ({ ...(current?.symbol === symbol ? current : { symbol }), info, status, performance, prediction, predictionHistory })); setLoading(false)
    }
    load().catch((error) => { if (mounted && error.name !== 'AbortError') { setLoadError(error.message); setLoading(false) } })
    return () => { mounted = false; controller.abort() }
  }, [symbol, refresh])
  useEffect(() => {
    const controller = new AbortController(); let mounted = true
    const days = RANGES.find(([label]) => label === range)?.[1] || 90
    const common = { fromDate: rangeStart(days), toDate: todayIso(), signal: controller.signal }
    const capture = async (promise) => {
      try { return { value: await promise } } catch (error) { return error.name === 'AbortError' ? { aborted: true } : { error } }
    }
    async function loadRange() {
      setHistoryLoading(true)
      const [history, indicators] = await Promise.all([capture(getStockHistory(symbol, common)), capture(getIndicators(symbol, common))])
      if (!mounted || controller.signal.aborted) return
      setSnapshot((current) => ({ ...(current?.symbol === symbol ? current : { symbol }), history, indicators }))
      setHistoryLoading(false)
    }
    loadRange().catch((error) => { if (mounted && error.name !== 'AbortError') setHistoryLoading(false) })
    return () => { mounted = false; controller.abort() }
  }, [symbol, range, refresh])

  function toggleWatchlist(nextSymbol) { setWatchlist((current) => current.includes(nextSymbol) ? current.filter((item) => item !== nextSymbol) : [...current, nextSymbol]) }
  function selectStock(nextSymbol) {
    if (!stocks.some((stock) => stock.symbol === nextSymbol)) return
    setSymbol(nextSymbol)
    setPage((current) => current === 'Watchlist' ? 'Stock Explorer' : current)
  }
  const charts = <AnalyticsChart data={snapshot} loading={historyLoading} onRangeChange={setRange} onToggleIndicator={(key) => setVisibleIndicators((current) => ({ ...current, [key]: !current[key] }))} range={range} selectedIndicators={visibleIndicators} symbol={symbol} />
  return <div className={`app-shell theme-${theme}`}>
    <Sidebar mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} onNavigate={setPage} page={page} />
    <main className="main-area"><StockSearch backendStatus={backendStatus} mobileOpen={mobileOpen} onMenu={() => setMobileOpen((value) => !value)} onSelect={selectStock} symbol={symbol} />
      {stockListError && <div className="global-error"><ErrorBox>{stockListError}</ErrorBox></div>}
      {page === 'Overview' && <OverviewPage data={snapshot} error={loadError} loading={loading} onRetry={() => setRefresh((value) => value + 1)} onSelect={selectStock} stocks={stocks} symbol={symbol}>{charts}</OverviewPage>}
      {page === 'Stock Explorer' && <ExplorerPage data={snapshot} error={loadError} loading={loading} onRetry={() => setRefresh((value) => value + 1)} symbol={symbol}>{charts}</ExplorerPage>}
      {page === 'Watchlist' && <WatchlistPage onSelect={selectStock} onToggle={toggleWatchlist} stocks={stocks} symbols={watchlist} />}
      {page === 'AI Assistance' && <AssistancePage data={snapshot} symbol={symbol} />}
      {page === 'Profile' && <ProfilePage theme={theme} watchlistCount={watchlist.length} />}
      {page === 'Settings' && <SettingsPage onThemeChange={setTheme} theme={theme} />}
      <footer className="app-footer"><span>StockIQ · Historical analytics for NSE equities</span><span>Persisted data and model estimates are labelled separately.</span></footer>
    </main>
  </div>
}

export default App
