import { useEffect, useState } from 'react'
import {
  getAnomalies,
  getMarketCandles,
  getMarketSummary,
  getSystemHealth,
  MARKET_SYMBOLS,
  type AnomalyEvaluation,
  type ComponentHealth,
  type MarketCandle,
  type MarketSymbol,
  type MarketSummaryResponse,
  type SystemHealthResponse,
} from './api'
import './App.css'

function numeric(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null
  const result = Number(value)
  return Number.isFinite(result) ? result : null
}

function formatPrice(value: unknown): string {
  const amount = numeric(value)
  if (amount === null) return '—'

  return new Intl.NumberFormat('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: amount >= 1000 ? 2 : 6,
  }).format(amount)
}

function formatPercent(value: unknown): string {
  const amount = numeric(value)
  if (amount === null) return '—'
  return `${amount >= 0 ? '+' : ''}${amount.toFixed(3)}%`
}

function formatVolume(value: unknown): string {
  const amount = numeric(value)
  if (amount === null) return '—'

  return new Intl.NumberFormat('en-US', {
    notation: 'compact',
    maximumFractionDigits: 2,
  }).format(amount)
}

function formatTimestamp(value: string | null | undefined): string {
  if (!value) return 'Not available'

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return date.toLocaleString()
}

function healthLabel(status: ComponentHealth | undefined): string {
  if (!status) return 'Not reported'
  return status.charAt(0).toUpperCase() + status.slice(1)
}

function healthClass(status: ComponentHealth | undefined): string {
  if (status === 'available') return 'healthy'
  if (status === 'unavailable') return 'unhealthy'
  return 'neutral'
}

function App() {
  const [selectedSymbol, setSelectedSymbol] =
    useState<MarketSymbol>('BTCUSDT')

  const [summary, setSummary] =
    useState<MarketSummaryResponse | null>(null)

  const [health, setHealth] =
    useState<SystemHealthResponse | null>(null)

  const [evaluations, setEvaluations] =
    useState<AnomalyEvaluation[]>([])

  const [candles, setCandles] =
    useState<MarketCandle[]>([])

  const [dashboardLoading, setDashboardLoading] = useState(true)
  const [candlesLoading, setCandlesLoading] = useState(true)
  const [dashboardError, setDashboardError] = useState<string | null>(null)
  const [candleError, setCandleError] = useState<string | null>(null)
  const [lastUpdated, setLastUpdated] = useState<string | null>(null)

  useEffect(() => {
    let active = true

    const refreshDashboard = async () => {
      const results = await Promise.allSettled([
        getMarketSummary(),
        getSystemHealth(),
        getAnomalies(),
      ])

      if (!active) return

      const errors: string[] = []

      if (results[0].status === 'fulfilled') {
        setSummary(results[0].value)
      } else {
        errors.push('Market summary')
      }

      if (results[1].status === 'fulfilled') {
        setHealth(results[1].value)
      } else {
        errors.push('System health')
      }

      if (results[2].status === 'fulfilled') {
        setEvaluations(results[2].value.evaluations ?? [])
      } else {
        errors.push('Anomaly evaluations')
      }

      setDashboardError(
        errors.length > 0
          ? `Unable to retrieve: ${errors.join(', ')}.`
          : null,
      )

      setDashboardLoading(false)
      setLastUpdated(new Date().toISOString())
    }

    void refreshDashboard()

    const interval = window.setInterval(() => {
      void refreshDashboard()
    }, 30000)

    return () => {
      active = false
      window.clearInterval(interval)
    }
  }, [])

  useEffect(() => {
    let active = true

    const loadCandles = async () => {
      try {
        const response = await getMarketCandles(selectedSymbol, 60)

        if (!active) return

        setCandles(response.candles ?? [])
        setCandleError(null)
      } catch (error) {
        if (!active) return

        setCandles([])
        setCandleError(
          error instanceof Error
            ? error.message
            : 'Unable to retrieve candle history.',
        )
      } finally {
        if (active) setCandlesLoading(false)
      }
    }

    void loadCandles()

    return () => {
      active = false
    }
  }, [selectedSymbol])

  const selectedMarket = summary?.markets?.[selectedSymbol]
  const latestCandle = selectedMarket?.latest_candle ?? null

  const selectedEvaluations = evaluations.filter(
    (item) => item.symbol === selectedSymbol,
  )

  const totalAnomalies = evaluations.reduce(
    (total, item) => total + (numeric(item.anomaly_count) ?? 0),
    0,
  )

  const chartValues = candles
    .map((candle) => numeric(candle.close))
    .filter((value): value is number => value !== null)

  const chartPoints = chartValues.map((value, index) => {
    const minimum = Math.min(...chartValues)
    const maximum = Math.max(...chartValues)
    const range = maximum - minimum || 1

    const x = chartValues.length > 1
      ? (index / (chartValues.length - 1)) * 100
      : 50

    const y = 90 - ((value - minimum) / range) * 80

    return `${x},${y}`
  }).join(' ')

  const high = numeric(latestCandle?.high)
  const low = numeric(latestCandle?.low)
  const open = numeric(latestCandle?.open)

  const candleRangePercent =
    high !== null && low !== null && open !== null && open !== 0
      ? ((high - low) / open) * 100
      : null

  const change = selectedMarket?.change_from_previous_candle_percent

  const systemComponents = health?.components

  const overallHealth = health?.status
    ? health.status.toUpperCase()
    : 'UNKNOWN'

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">M</div>
          <div>
            <div className="brand-name">MARKET<span>INTEL</span></div>
            <div className="brand-caption">ANOMALY DETECTION PLATFORM</div>
          </div>
        </div>

        <div className="nav-label">WORKSPACE</div>
        <nav className="navigation">
          <a className="nav-item active" href="#overview">
            <span className="nav-icon">◉</span> Overview
          </a>
          <a className="nav-item" href="#market">
            <span className="nav-icon">▦</span> Market analysis
          </a>
          <a className="nav-item" href="#anomalies">
            <span className="nav-icon">⌁</span> Anomaly detection
          </a>
          <a className="nav-item" href="#alerts">
            <span className="nav-icon">♧</span> Alert history
          </a>
        </nav>

        <div className="nav-label system-label">SYSTEM</div>
        <nav className="navigation">
          <a className="nav-item" href="#health">
            <span className="nav-icon">◈</span> Infrastructure health
          </a>
          <a className="nav-item" href="#settings">
            <span className="nav-icon">⚙</span> Settings
          </a>
        </nav>

        <div className="sidebar-bottom">
          <div className="connection-indicator">
            <span className={`status-dot ${healthClass(systemComponents?.dashboard_api)}`} />
            <span>
              {systemComponents?.dashboard_api === 'available'
                ? 'API connected'
                : 'API status unknown'}
            </span>
          </div>
          <div className="sidebar-version">AWS LIVE MARKET ANOMALY TRACKER</div>
          <div className="sidebar-version">Dashboard interface</div>
        </div>
      </aside>

      <section className="main-content">
        <header className="topbar">
          <div className="breadcrumb">
            WORKSPACE <span>/</span> <strong>Overview</strong>
          </div>
          <div className="topbar-right">
            <span className="environment-tag">DEVELOPMENT</span>
            <div className="user-avatar">U</div>
          </div>
        </header>

        <div className="dashboard-content" id="overview">
          <section className="page-heading">
            <div>
              <div className="eyebrow">MARKET INTELLIGENCE / OVERVIEW</div>
              <h1>Market overview</h1>
              <p className="page-description">
                Cryptocurrency monitoring and anomaly intelligence.
              </p>
            </div>
            <div className="live-status">
              <span className={`status-dot ${healthClass(systemComponents?.dashboard_api)}`} />
              {systemComponents?.dashboard_api === 'available'
                ? 'API connected'
                : 'Awaiting API verification'}
            </div>
          </section>

          {dashboardError && (
            <div className="panel" role="alert">
              <strong>Dashboard API warning</strong>
              <p>{dashboardError}</p>
            </div>
          )}

          <section className="market-section" id="market">
            <div className="section-heading">
              <div>
                <h2>Market snapshot</h2>
                <p>Latest verified market prices and candle movements</p>
              </div>
              <span className="data-label">
                {summary ? 'API DATA CONNECTED' : 'WAITING FOR API DATA'}
              </span>
            </div>

            <div className="market-grid">
              {MARKET_SYMBOLS.map((symbol) => {
                const market = summary?.markets?.[symbol]
                const candle = market?.latest_candle

                return (
                  <button
                    className={`market-card ${selectedSymbol === symbol ? 'selected' : ''}`}
                    key={symbol}
                    onClick={() => setSelectedSymbol(symbol)}
                    type="button"
                  >
                    <div className="market-card-top">
                      <span className="asset-symbol">{symbol}</span>
                      <span className="asset-type">SPOT</span>
                    </div>
                    <div className="market-price">
                      {market?.available && candle
                        ? formatPrice(candle.close)
                        : dashboardLoading
                          ? 'Loading...'
                          : '—'}
                    </div>
                    <div className="market-card-bottom">
                      <span className="muted-text">
                        {market?.available && candle
                          ? `Previous candle: ${formatPercent(market.change_from_previous_candle_percent)}`
                          : 'No market records available'}
                      </span>
                      <span className="market-arrow">↗</span>
                    </div>
                  </button>
                )
              })}
            </div>
          </section>

          <section className="chart-section panel" id="analysis">
            <div className="panel-heading">
              <div>
                <h2>Price analysis</h2>
                <p>{selectedSymbol} · Historical candle close prices</p>
              </div>
              <span className="panel-counter">
                {candles.length} CANDLES
              </span>
            </div>

            <div className="chart-placeholder">
              {candlesLoading ? (
                <>
                  <h3>Loading candle history</h3>
                  <p>Retrieving verified records from the dashboard API.</p>
                </>
              ) : candleError ? (
                <>
                  <h3>Unable to load candle history</h3>
                  <p>{candleError}</p>
                </>
              ) : chartValues.length > 1 ? (
                <div className="chart-visual">
                  <svg
                    viewBox="0 0 100 100"
                    role="img"
                    aria-label={`${selectedSymbol} historical closing prices`}
                    preserveAspectRatio="none"
                  >
                    <polyline
                      points={chartPoints}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      vectorEffect="non-scaling-stroke"
                    />
                  </svg>
                  <div className="chart-range">
                    <span>Low: {formatPrice(Math.min(...chartValues))}</span>
                    <span>High: {formatPrice(Math.max(...chartValues))}</span>
                  </div>
                </div>
              ) : (
                <>
                  <div className="chart-placeholder-icon">▦</div>
                  <h3>No candle history available</h3>
                  <p>
                    Historical prices will appear when verified market
                    records are available from the ingestion pipeline.
                  </p>
                  <span className="chart-symbol">{selectedSymbol}</span>
                </>
              )}
            </div>
            <div className="chart-footer">
              <span>DATA SOURCE: DASHBOARD API</span>
              <span>INTERVAL: 1 MINUTE</span>
            </div>
          </section>

          <section className="metrics-grid">
            <MetricCard
              title="PREVIOUS CANDLE CHANGE"
              value={formatPercent(change)}
              detail="Compared with preceding candle"
            />
            <MetricCard
              title="LATEST CANDLE BASE VOLUME"
              value={formatVolume(latestCandle?.base_volume)}
              detail="Latest available candle"
            />
            <MetricCard
              title="LATEST CANDLE RANGE"
              value={candleRangePercent === null
                ? '—'
                : `${candleRangePercent.toFixed(3)}%`}
              detail="High-to-low range relative to open"
            />
            <MetricCard
              title="DETECTED ANOMALIES"
              value={String(totalAnomalies)}
              detail={`${evaluations.length} evaluation records`}
            />
          </section>

          <section className="lower-grid">
            <div className="panel anomaly-panel" id="anomalies">
              <div className="panel-heading">
                <div>
                  <h2>Anomaly intelligence</h2>
                  <p>Detector findings for {selectedSymbol}</p>
                </div>
                <span className="panel-counter">
                  {selectedEvaluations.length} EVALUATIONS
                </span>
              </div>

              {selectedEvaluations.length > 0 ? (
                <div className="anomaly-list">
                  {selectedEvaluations.slice(0, 10).map((item, index) => (
                    <div className="anomaly-record" key={`${item.symbol}-${item.candle_start}-${index}`}>
                      <strong>{item.symbol}</strong>
                      <span>
                        Status: {item.evaluation_status ?? 'Unknown'}
                      </span>
                      <span>
                        Anomalies: {item.anomaly_count}
                      </span>
                      <span>
                        Notification: {item.notification_status ?? 'Unknown'}
                      </span>
                      <span>
                        Candle: {item.candle_start ?? 'Not available'}
                      </span>
                      {item.anomalies.map((anomaly, anomalyIndex) => (
                        <pre key={anomalyIndex}>
                          {JSON.stringify(anomaly, null, 2)}
                        </pre>
                      ))}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="empty-state">
                  <div className="empty-icon">⌁</div>
                  <strong>No anomaly records available</strong>
                  <p>
                    No evaluation records were returned for {selectedSymbol}.
                    This does not establish that the market has no anomalies.
                  </p>
                </div>
              )}

              <div className="anomaly-legend">
                <span><i className="legend-dot price" /> Price movement</span>
                <span><i className="legend-dot statistical" /> Statistical outlier</span>
                <span><i className="legend-dot volume" /> Volume spike</span>
              </div>
            </div>

            <div className="panel health-panel" id="health">
              <div className="panel-heading">
                <div>
                  <h2>System health</h2>
                  <p>Dashboard API health response</p>
                </div>
                <span className="panel-counter">{overallHealth}</span>
              </div>

              <HealthRow
                name="Dashboard API"
                detail={healthLabel(systemComponents?.dashboard_api)}
                status={systemComponents?.dashboard_api}
              />
              <HealthRow
                name="DynamoDB"
                detail={healthLabel(systemComponents?.dynamodb)}
                status={systemComponents?.dynamodb}
              />
              <HealthRow
                name="Market ingestion"
                detail={healthLabel(systemComponents?.ingestion)}
                status={systemComponents?.ingestion}
              />
              <HealthRow
                name="Anomaly evaluation"
                detail={healthLabel(systemComponents?.evaluation)}
                status={systemComponents?.evaluation}
              />
              <HealthRow
                name="Alert delivery"
                detail={healthLabel(systemComponents?.alert_delivery)}
                status={systemComponents?.alert_delivery}
              />

              <p className="health-note">
                Kinesis stream status is not exposed by this health endpoint.
              </p>
            </div>
          </section>

          <section className="panel activity-panel" id="alerts">
            <div className="panel-heading">
              <div>
                <h2>Recent activity</h2>
                <p>Latest available evaluation records</p>
              </div>
              <span className="panel-counter">
                {evaluations.length} RECORDS
              </span>
            </div>
            {evaluations.length > 0 ? (
              <div className="activity-list">
                {evaluations.slice(0, 10).map((item, index) => (
                  <div className="activity-empty" key={`${item.symbol}-${item.candle_start}-${index}`}>
                    {item.symbol} · {item.evaluation_status ?? 'Unknown'} ·
                    {' '}{item.anomaly_count} anomalies ·
                    {' '}{item.candle_start ?? 'Timestamp unavailable'}
                  </div>
                ))}
              </div>
            ) : (
              <div className="activity-empty">
                No evaluation records were returned by the API.
              </div>
            )}
          </section>

          <footer className="dashboard-footer">
            <span>MARKET INTELLIGENCE PLATFORM</span>
            <span>
              {lastUpdated
                ? `LAST API REFRESH: ${formatTimestamp(lastUpdated)}`
                : 'WAITING FOR API RESPONSE'}
            </span>
          </footer>
        </div>
      </section>
    </main>
  )
}

function MetricCard({
  title,
  value,
  detail,
}: {
  title: string
  value: string
  detail: string
}) {
  return (
    <div className="metric-card">
      <div className="metric-title">{title}</div>
      <div className="metric-value">{value}</div>
      <div className="metric-detail">{detail}</div>
    </div>
  )
}

function HealthRow({
  name,
  detail,
  status,
}: {
  name: string
  detail: string
  status?: ComponentHealth
}) {
  return (
    <div className="health-row">
      <div className="health-name">
        <span className={`status-dot ${healthClass(status)}`} />
        {name}
      </div>
      <span className="health-detail">{detail}</span>
    </div>
  )
}

export default App
