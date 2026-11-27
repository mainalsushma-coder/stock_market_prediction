import { useEffect, useState } from 'react'
import './App.css'
import { getHealth } from './services/api.js'

const navigation = [
  { label: 'Overview', icon: '◫', active: true },
  { label: 'Watchlist', icon: '☆' },
]

const markets = [
  { name: 'NIFTY 50', symbol: 'NSE: NIFTY', icon: 'N', tone: 'violet' },
  { name: 'SENSEX', symbol: 'BSE: SENSEX', icon: 'S', tone: 'blue' },
]

const watchlist = [
  { symbol: 'RELIANCE', name: 'Reliance Industries', tone: 'blue', mark: 'R' },
  { symbol: 'TCS', name: 'Tata Consultancy Services', tone: 'violet', mark: 'T' },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', tone: 'green', mark: 'H' },
  { symbol: 'INFY', name: 'Infosys Limited', tone: 'orange', mark: 'i' },
]

function Icon({ children, className = '' }) {
  return <span className={`icon ${className}`} aria-hidden="true">{children}</span>
}

function Sidebar() {
  return (
    <aside className="sidebar">
      <a className="brand" href="#overview" aria-label="StockIQ home">
        <span className="brand-mark"><span /></span><span>Stock<span className="brand-accent">IQ</span></span>
      </a>
      <div className="side-label">WORKSPACE</div>
      <nav className="side-nav" aria-label="Main navigation">
        {navigation.map(({ label, icon, active }) => (
          <a className={`nav-link${active ? ' active' : ''}`} href={`#${label.toLowerCase().replace(' ', '-')}`} key={label}>
            <Icon>{icon}</Icon><span>{label}</span>{label === 'AI Insights' && <span className="new-tag">NEW</span>}
          </a>
        ))}
      </nav>
      <div className="sidebar-bottom">
        <div className="help-card"><span className="help-spark">✦</span><strong>Invest smarter</strong><p>Your market edge starts here.</p><a href="#insights">Explore AI insights <span>↗</span></a></div>
        <div className="user-mini"><div className="avatar">JD</div><div><strong>Jordan Davis</strong><small>Free plan</small></div><span className="more">···</span></div>
      </div>
    </aside>
  )
}

function Topbar({ backendStatus }) {
  const [query, setQuery] = useState('')
  return (
    <header className="topbar">
      <label className="search-box"><Icon>⌕</Icon><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search stocks, indices..." aria-label="Search stocks and indices" /><kbd>⌘ K</kbd></label>
      <div className="top-actions"><span className={`connection backend-connection ${backendStatus}`} role="status" aria-live="polite"><i /> Backend {backendStatus}</span><button className="icon-button" aria-label="Notifications">♧<i /></button><button className="profile-button"><span className="avatar">JD</span><span className="profile-name">Jordan Davis</span><span className="chevron">⌄</span></button></div>
    </header>
  )
}

function MarketCard({ market }) {
  return <article className="market-card">
    <div className="market-card-top"><div className={`market-icon ${market.tone}`}>{market.icon}</div><span className="market-symbol">{market.symbol}</span><span className="card-menu">···</span></div>
    <div className="market-name">{market.name}</div>
    <div className="market-value">— <span>INR</span></div>
    <div className="market-footer"><span className="muted">Waiting for market data</span><span className="sparkline">⌁</span></div>
  </article>
}

function Watchlist() {
  return <section className="panel watchlist-panel" id="watchlist">
    <div className="panel-heading"><div><h2>Your watchlist</h2><p>Keep an eye on your favorites</p></div><button className="text-button">View all <span>↗</span></button></div>
    <div className="watchlist-labels"><span>COMPANY</span><span>PRICE</span><span>CHANGE</span></div>
    <div className="stock-list">{watchlist.map((stock) => <div className="stock-row" key={stock.symbol}><div className="stock-company"><span className={`stock-mark ${stock.tone}`}>{stock.mark}</span><div><strong>{stock.symbol}</strong><small>{stock.name}</small></div></div><span className="stock-placeholder">—</span><span className="stock-placeholder">—</span></div>)}</div>
    <div className="watchlist-note">Demo watchlist · Prices appear when market data is connected</div>
  </section>
}

function Insights() {
  return <section className="panel insights-panel" id="ai-insights">
    <div className="panel-heading"><div className="insight-title"><span className="insight-icon">✧</span><div><h2>AI Insights</h2><p>More context for your market view</p></div></div><span className="coming-soon">COMING SOON</span></div>
    <div className="insight-empty"><div className="insight-orb">✧</div><div><strong>Insights are on the way</strong><p>AI powered market summaries and watchlist signals will be available here in a future update.</p></div></div>
  </section>
}

function App() {
  const [backendStatus, setBackendStatus] = useState('checking')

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

  return <div className="app-shell" id="overview"><Sidebar /><main className="main-area"><Topbar backendStatus={backendStatus} /><div className="dashboard-content">
    <div className="page-heading"><div><div className="eyebrow"><span className="live-dot" /> MARKET SNAPSHOT <span className="eyebrow-divider">/</span> INDIA</div><h1>Market Overview</h1><p className="page-subtitle">Your market at a glance. Stay informed, invest with confidence.</p></div><button className="date-button"><span>▦</span> Today, 27 Nov 2026 <span className="chevron">⌄</span></button></div>
    <div className="status-banner"><span className="status-icon">i</span><span><strong>Market data isn’t connected yet.</strong> Values and insights will appear here once a data provider is configured.</span><span className="demo-pill">PREVIEW</span></div>
    <div className="section-heading"><div><h2>Market indices</h2><p>Key benchmarks at a glance</p></div><span className="as-of">— No live data</span></div>
    <div className="market-grid">{markets.map((market) => <MarketCard market={market} key={market.name} />)}</div>
    <div className="content-grid"><Watchlist /><Insights /></div>
    <footer className="footer"><span>StockIQ <span className="footer-sep">·</span> Your intelligent market companion</span><span>Market data provided for informational purposes</span></footer>
  </div></main></div>
}

export default App
