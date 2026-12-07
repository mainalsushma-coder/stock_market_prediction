import { useEffect, useMemo, useState } from 'react'
import './App.css'
import { generatePrediction, getHealth, getPredictionHistory, getStockHistory, getStockInfo, searchStocks } from './services/api.js'

const navigation = [
  { label: 'Overview', icon: '◉' },
  { label: 'Watchlist', icon: '☆' },
  { label: 'AI Assistance', icon: '✧' },
  { label: 'Profile', icon: '○' },
  { label: 'Settings', icon: '⚙' },
]

function Icon({ children, className = '' }) {
  return <span className={`icon ${className}`} aria-hidden="true">{children}</span>
}

function Sidebar({ activePage, onNavigate }) {
  return (
    <aside className="sidebar">
      <a className="brand" href="#overview" aria-label="StockIQ home">
        <span className="brand-mark"><span /></span><span>Stock<span className="brand-accent">IQ</span></span>
      </a>
      <div className="side-label">WORKSPACE</div>
      <nav className="side-nav" aria-label="Main navigation">
        {navigation.map(({ label, icon }) => (
          <button className={`nav-link${activePage === label ? ' active' : ''}`} onClick={() => onNavigate(label)} key={label} type="button">
            <Icon>{icon}</Icon><span>{label}</span>{label === 'AI Assistance' && <span className="new-tag">MODEL</span>}
          </button>
        ))}
      </nav>
      <div className="sidebar-bottom">
        <div className="help-card"><span className="help-spark">✦</span><strong>Experimental forecasts</strong><p>Compare model estimates with a persistence baseline.</p><button onClick={() => onNavigate('AI Assistance')} type="button">View model evidence <span>↗</span></button></div>
        <div className="user-mini"><div className="avatar">IQ</div><div><strong>Local MVP</strong><small>No account connected</small></div></div>
      </div>
    </aside>
  )
}

function Topbar({ backendStatus, symbol, onSymbolChange }) {
  const [query, setQuery] = useState('')
  const [matches, setMatches] = useState([])
  const [searchError, setSearchError] = useState('')

  useEffect(() => {
    if (!query.trim()) return undefined
    let active = true
    const timer = window.setTimeout(() => {
      searchStocks(query).then((results) => {
        if (active) {
          setMatches(results)
          setSearchError(results.length ? '' : 'No supported stock found')
        }
      }).catch((error) => { if (active) setSearchError(error.message) })
    }, 180)
    return () => { active = false; window.clearTimeout(timer) }
  }, [query])

  function chooseStock(nextSymbol) {
    onSymbolChange(nextSymbol)
    setQuery('')
    setMatches([])
    setSearchError('')
  }

  async function submit(event) {
    event.preventDefault()
    if (matches[0]) chooseStock(matches[0].symbol)
    else if (query.trim()) {
      try {
        const results = await searchStocks(query)
        if (results[0]) chooseStock(results[0].symbol)
        else setSearchError('No supported stock found')
      } catch (error) {
        setSearchError(error.message)
      }
    }
  }

  return (
    <header className="topbar">
      <div className="search-wrap">
        <form className="search-box" onSubmit={submit} role="search">
          <Icon>⌕</Icon><input value={query} onChange={(event) => { setQuery(event.target.value); setSearchError('') }} placeholder="Search supported stocks..." aria-label="Search stocks" />
          <kbd>Enter</kbd>
        </form>
        {query && <div className="search-results" role="listbox">
          {matches.map((match) => <button key={match.symbol} onClick={() => chooseStock(match.symbol)} type="button" role="option"><span className="stock-mark blue">{match.symbol[0]}</span><span><strong>{match.symbol}</strong><small>{match.company_name}</small></span></button>)}
          {!matches.length && <p>{searchError || 'Searching…'}</p>}
        </div>}
      </div>
      <div className="top-actions"><span className={`connection backend-connection ${backendStatus}`} role="status" aria-live="polite"><i /> Backend {backendStatus}</span><span className="selected-symbol">{symbol}</span></div>
    </header>
  )
}

function MarketCard({ market }) {
  return <article className="market-card">
    <div className="market-card-top"><span className="market-symbol">{market.label}</span></div>
    <div className="market-value">{market.value}</div>
    <div className="market-footer"><span className="muted">{market.detail}</span></div>
  </article>
}

function Watchlist({ stock, price, change, onSelect }) {
  return <section className="panel watchlist-panel" id="watchlist">
    <div className="panel-heading"><div><h2>Supported stock</h2><p>Symbols with a saved model</p></div></div>
    <div className="watchlist-labels"><span>COMPANY</span><span>PRICE</span><span>CHANGE</span></div>
    {stock && <button className="stock-row stock-row-button" onClick={onSelect} type="button"><span className="stock-company"><span className="stock-mark blue">R</span><span><strong>{stock.symbol}</strong><small>{stock.company_name}</small></span></span><span className="stock-placeholder">{price}</span><span className="stock-placeholder">{change}</span></button>}
    {!stock && <div className="empty-state">Supported stock list is unavailable.</div>}
    <div className="watchlist-note">Market values come from the latest Upstox response.</div>
  </section>
}

function Insights({ prediction }) {
  return <section className="panel insights-panel" id="ai-insights">
    <div className="panel-heading"><div className="insight-title"><span className="insight-icon">✧</span><div><h2>AI Assistance</h2><p>Transparent model context</p></div></div><span className="coming-soon">EXPERIMENTAL</span></div>
    <div className="insight-empty"><div className="insight-orb">✧</div><div><strong>{prediction?.model_name || 'Model unavailable'}</strong><p>{prediction ? `Walk-forward MAE ₹${prediction.validation.model_mean_mae.toFixed(2)}; persistence baseline ₹${prediction.validation.baseline_mean_mae.toFixed(2)}.` : 'A model response is not available.'}</p></div></div>
  </section>
}

function PriceChart({ candles, symbol }) {
  const path = useMemo(() => {
    if (!candles?.length) return ''
    const closes = candles.map((candle) => candle.close)
    const min = Math.min(...closes)
    const spread = Math.max(...closes) - min || 1
    return closes.map((close, index) => {
      const x = index / Math.max(closes.length - 1, 1) * 640
      const y = 150 - (close - min) / spread * 132
      return `${index ? 'L' : 'M'} ${x.toFixed(1)} ${y.toFixed(1)}`
    }).join(' ')
  }, [candles])

  if (!candles?.length) return <div className="empty-state">No historical candles were returned.</div>
  return <div className="chart-wrap">
    <svg className="price-chart" viewBox="0 0 640 170" role="img" aria-label={`${symbol} daily closing prices`} preserveAspectRatio="none">
      <path className="chart-gridline" d="M0 18H640 M0 84H640 M0 150H640" />
      <path className="chart-line" d={path} />
    </svg>
    <div className="chart-dates"><span>{candles[0].date}</span><span>{candles[candles.length - 1].date}</span></div>
  </div>
}

function PredictionHistory({ items }) {
  return <section className="panel prediction-history-panel">
    <div className="panel-heading"><div><h2>Prediction history</h2><p>Saved forecasts from this application</p></div></div>
    {!items?.length ? <div className="empty-state">No predictions have been saved yet.</div> : <div className="history-table">
      <div className="history-table-head"><span>AS OF</span><span>LATEST CLOSE</span><span>PREDICTED CLOSE</span><span>CHANGE</span></div>
      {items.slice(0, 6).map((item) => <div className="history-table-row" key={item.id}>
        <span>{item.as_of_date}</span><span>₹{item.latest_close.toFixed(2)}</span><span>₹{item.predicted_close.toFixed(2)}</span><span>{item.predicted_change_percent >= 0 ? '+' : ''}{item.predicted_change_percent.toFixed(2)}%</span>
      </div>)}
    </div>}
  </section>
}

function InfoPage({ page, prediction }) {
  if (page === 'AI Assistance') return <div className="dashboard-content">
    <div className="page-heading"><div><div className="eyebrow">MODEL DETAILS</div><h1>AI Assistance</h1><p className="page-subtitle">StockIQ provides a transparent price estimate, not a chat assistant.</p></div></div>
    <Insights prediction={prediction} />
    <section className="panel info-note"><h2>How to read this estimate</h2><p>The model uses recent OHLCV data, daily return, and 5- and 10-session moving averages. Walk-forward validation compares its price error with predicting that the next close equals the current close. {prediction && (prediction.model_beats_baseline ? 'The selected model has lower average error in this validation.' : 'The persistence baseline has lower average error in this validation.')}</p></section>
  </div>
  return <div className="dashboard-content"><div className="page-heading"><div><div className="eyebrow">WORKSPACE</div><h1>{page}</h1><p className="page-subtitle">{page === 'Profile' ? 'User accounts are not connected in this MVP.' : 'Application preferences are not connected in this MVP.'}</p></div></div><section className="panel info-note"><h2>{page} unavailable</h2><p>This screen needs account and settings services that are outside the current MVP scope.</p></section></div>
}

function App() {
  const [backendStatus, setBackendStatus] = useState('checking')
  const [activePage, setActivePage] = useState('Overview')
  const [symbol, setSymbol] = useState('RELIANCE')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [data, setData] = useState(null)

  useEffect(() => {
    let active = true

    getHealth()
      .then((health) => {
        if (active) setBackendStatus(health.status === 'healthy' ? 'connected' : 'disconnected')
      })
      .catch(() => {
        if (active) setBackendStatus('disconnected')
      })

    return () => { active = false }
  }, [])

  useEffect(() => {
    let active = true
    Promise.allSettled([getStockInfo(symbol), getStockHistory(symbol), generatePrediction(symbol)])
      .then(async ([infoResult, historyResult, predictionResult]) => {
        if (!active) return
        if (infoResult.status === 'rejected') throw infoResult.reason
        if (historyResult.status === 'rejected') throw historyResult.reason
        const prediction = predictionResult.status === 'fulfilled' ? predictionResult.value : null
        let predictionHistory = []
        try { predictionHistory = await getPredictionHistory(symbol) } catch { /* optional history panel */ }
        if (!active) return
        setData({ info: infoResult.value, history: historyResult.value, prediction, predictionHistory })
        if (predictionResult.status === 'rejected') setError(`Prediction unavailable: ${predictionResult.reason.message}`)
      })
      .catch((failure) => { if (active) setError(failure.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [symbol])

  const prediction = data?.prediction
  const latestClose = data?.history?.candles?.at(-1)?.close
  const latestDate = data?.history?.candles?.at(-1)?.date
  const latestCloseLabel = Number.isFinite(latestClose) ? `₹${latestClose.toFixed(2)}` : 'Unavailable'
  const change = prediction ? `${prediction.predicted_change_percent >= 0 ? '+' : ''}${prediction.predicted_change_percent.toFixed(2)}%` : 'Unavailable'
  const today = new Date().toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })

  return <div className="app-shell" id="overview">
    <Sidebar activePage={activePage} onNavigate={setActivePage} />
    <main className="main-area">
      <Topbar backendStatus={backendStatus} symbol={symbol} onSymbolChange={(next) => { if (next !== symbol) { setLoading(true); setError(''); setData(null); setSymbol(next) } setActivePage('Overview') }} />
      {activePage === 'Overview' && <div className="dashboard-content">
        <div className="page-heading"><div><div className="eyebrow"><span className="live-dot" /> STOCK DATA <span className="eyebrow-divider">/</span> NSE</div><h1>{data?.info.company_name || 'Stock overview'}</h1><p className="page-subtitle">{symbol} · Historical market data and an experimental next-trading-day estimate.</p></div><span className="date-button">Today, {today}</span></div>
        {error && <div className="error-banner" role="alert">{error}</div>}
        {loading && <div className="loading-state" role="status"><span className="loading-spinner" /> Loading market data and model prediction…</div>}
        {!loading && data && <>
          <div className="data-asof">Historical data through {data.history.candles.at(-1)?.date || '—'} · {data.history.count} daily candles</div>
          <div className="market-grid">
            <MarketCard market={{ label: 'LATEST CLOSE', value: latestCloseLabel, detail: `As of ${latestDate || '—'}` }} />
            <MarketCard market={{ label: 'PREDICTED NEXT CLOSE', value: prediction ? `₹${prediction.predicted_next_close.toFixed(2)}` : 'Unavailable', detail: 'Experimental model estimate' }} />
            <MarketCard market={{ label: 'PREDICTED CHANGE', value: change, detail: 'Compared with latest close' }} />
          </div>
          <div className="content-grid data-content-grid">
            <section className="panel chart-panel"><div className="panel-heading"><div><h2>{symbol} historical close</h2><p>Daily close · Upstox historical candles</p></div><span className="as-of">{data.history.count} sessions</span></div><PriceChart candles={data.history.candles} symbol={symbol} /></section>
            {prediction ? <section className="panel performance-panel"><div className="panel-heading"><div><h2>Model performance</h2><p>Walk-forward mean absolute error (₹)</p></div><span className={`performance-badge ${prediction.model_beats_baseline ? 'positive' : 'caution'}`}>{prediction.model_beats_baseline ? 'Ahead of baseline' : 'Baseline performs better'}</span></div><div className="comparison-row"><span>{prediction.model_name}</span><strong>₹{prediction.validation.model_mean_mae.toFixed(2)}</strong></div><div className="comparison-row"><span>Persistence baseline</span><strong>₹{prediction.validation.baseline_mean_mae.toFixed(2)}</strong></div><p className="model-disclosure">Experimental estimate. {prediction.model_beats_baseline ? 'The selected model has lower average validation error.' : 'The persistence baseline has lower average validation error.'} This prediction is not a guarantee of future prices.</p></section> : <section className="panel performance-panel"><div className="empty-state">Model performance is unavailable until the prediction endpoint responds.</div></section>}
          </div>
          <div className="content-grid"><Watchlist stock={data.info} price={latestCloseLabel} change={change} onSelect={() => setActivePage('Overview')} /><Insights prediction={prediction} /></div>
          <PredictionHistory items={data.predictionHistory} />
        </>}
        {!loading && !data && !error && <div className="empty-state">No market data is available yet.</div>}
        <footer className="footer"><span>StockIQ <span className="footer-sep">·</span> Indian equity research MVP</span><span>Data supplied by Upstox. Forecasts are experimental.</span></footer>
      </div>}
      {activePage === 'Watchlist' && <div className="dashboard-content"><div className="page-heading"><div><div className="eyebrow">WORKSPACE</div><h1>Supported stocks</h1><p className="page-subtitle">Only symbols connected to a trained model appear here.</p></div></div>{data?.info ? <Watchlist stock={data.info} price={latestCloseLabel} change={change} onSelect={() => setActivePage('Overview')} /> : <div className="loading-state">Loading supported stock…</div>}</div>}
      {['AI Assistance', 'Profile', 'Settings'].includes(activePage) && <InfoPage page={activePage} prediction={prediction} />}
    </main>
  </div>
}

export default App
