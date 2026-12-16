import { useEffect, useMemo, useRef } from 'react'
import {
  CandlestickSeries,
  HistogramSeries,
  createChart,
  createSeriesMarkers,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type UTCTimestamp,
} from 'lightweight-charts'
import type { AnomalyEvaluation, MarketCandle, MarketSymbol } from './api'

interface MarketChartProps {
  symbol: MarketSymbol
  candles: MarketCandle[]
  evaluations: AnomalyEvaluation[]
  loading: boolean
  error: string | null
}

interface ChartCandle {
  time: UTCTimestamp
  open: number
  high: number
  low: number
  close: number
  volume: number
}

function toTimestamp(value: number | string | null): number | null {
  if (value === null || value === '') return null

  const numeric = Number(value)

  if (Number.isFinite(numeric)) {
    return Math.floor(
      numeric > 100_000_000_000 ? numeric / 1000 : numeric,
    )
  }

  const parsed = Date.parse(String(value))

  return Number.isNaN(parsed) ? null : Math.floor(parsed / 1000)
}

function toNumber(value: number | string | null): number | null {
  if (value === null || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function formatPrice(value: number): string {
  return new Intl.NumberFormat('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value)
}

export default function MarketChart({
  symbol,
  candles,
  evaluations,
  loading,
  error,
}: MarketChartProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<ReturnType<typeof createChart> | null>(null)
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null)
  const markersRef = useRef<ISeriesMarkersPluginApi<UTCTimestamp> | null>(null)
  const hasInitialDataRef = useRef(false)

  const chartData = useMemo<ChartCandle[]>(() => {
    const parsed = candles.flatMap((candle) => {
      const timestamp = toTimestamp(
        candle.open_time ?? candle.candle_start,
      )
      const open = toNumber(candle.open)
      const high = toNumber(candle.high)
      const low = toNumber(candle.low)
      const close = toNumber(candle.close)
      const volume = toNumber(candle.base_volume)

      if (
        timestamp === null ||
        open === null ||
        high === null ||
        low === null ||
        close === null
      ) {
        return []
      }

      if (
        high < low ||
        high < Math.max(open, close) ||
        low > Math.min(open, close)
      ) {
        return []
      }

      return [{
        time: timestamp as UTCTimestamp,
        open,
        high,
        low,
        close,
        volume: Math.max(0, volume ?? 0),
      }]
    })

    const unique = new Map<number, ChartCandle>()

    parsed.forEach((candle) => {
      unique.set(Number(candle.time), candle)
    })

    return Array.from(unique.values()).sort(
      (a, b) => Number(a.time) - Number(b.time),
    )
  }, [candles])

  const markers = useMemo<SeriesMarker<UTCTimestamp>[]>(() => {
    const availableTimes = new Set(
      chartData.map((candle) => Number(candle.time)),
    )

    return evaluations
      .filter((evaluation) =>
        evaluation.symbol === symbol &&
        evaluation.anomaly_count > 0,
      )
      .flatMap((evaluation) => {
        const timestamp = toTimestamp(evaluation.candle_start)

        if (timestamp === null || !availableTimes.has(timestamp)) {
          return []
        }

        return [{
          time: timestamp as UTCTimestamp,
          position: 'aboveBar' as const,
          shape: 'arrowDown' as const,
          color: '#f59e0b',
          text: `Anomaly ×${evaluation.anomaly_count}`,
          size: 1,
        }]
      })
      .sort((a, b) => Number(a.time) - Number(b.time))
  }, [evaluations, chartData, symbol])

  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const chart = createChart(container, {
      width: container.clientWidth,
      height: 430,
      layout: {
        background: { color: '#0b1420' },
        textColor: '#91a4ba',
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: 'rgba(148, 163, 184, 0.07)' },
        horzLines: { color: 'rgba(148, 163, 184, 0.09)' },
      },
      crosshair: {
        vertLine: {
          color: 'rgba(148, 163, 184, 0.45)',
          width: 1,
          style: 2,
          labelBackgroundColor: '#26364a',
        },
        horzLine: {
          color: 'rgba(148, 163, 184, 0.45)',
          labelBackgroundColor: '#26364a',
        },
      },
      rightPriceScale: {
        borderColor: 'rgba(148, 163, 184, 0.16)',
        scaleMargins: { top: 0.08, bottom: 0.24 },
      },
      timeScale: {
        borderColor: 'rgba(148, 163, 184, 0.16)',
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 4,
      },
      localization: {
        priceFormatter: formatPrice,
      },
    })

    chartRef.current = chart

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#22c55e',
      downColor: '#ef4444',
      borderUpColor: '#22c55e',
      borderDownColor: '#ef4444',
      wickUpColor: '#22c55e',
      wickDownColor: '#ef4444',
      priceLineVisible: true,
      lastValueVisible: true,
    })

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceScaleId: 'volume',
      priceFormat: { type: 'volume' },
      lastValueVisible: false,
      priceLineVisible: false,
    })

    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
      visible: false,
    })

    candleSeriesRef.current = candleSeries
    volumeSeriesRef.current = volumeSeries
    markersRef.current = createSeriesMarkers<UTCTimestamp>(candleSeries as unknown as ISeriesApi<'Candlestick', UTCTimestamp>, [])

    const resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (entry) {
        chart.applyOptions({
          width: Math.floor(entry.contentRect.width),
        })
      }
    })

    resizeObserver.observe(container)

    return () => {
      resizeObserver.disconnect()
      chart.remove()
      chartRef.current = null
      candleSeriesRef.current = null
      volumeSeriesRef.current = null
      markersRef.current = null
      hasInitialDataRef.current = false
    }
  }, [])

  useEffect(() => {
    const candleSeries = candleSeriesRef.current
    const volumeSeries = volumeSeriesRef.current

    if (!candleSeries || !volumeSeries) return

    candleSeries.setData(
      chartData.map((candle) => ({
        time: candle.time,
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
      })),
    )

    volumeSeries.setData(
      chartData.map((candle) => ({
        time: candle.time,
        value: candle.volume,
        color: candle.close >= candle.open
          ? 'rgba(34, 197, 94, 0.38)'
          : 'rgba(239, 68, 68, 0.38)',
      })),
    )

    if (chartData.length > 0 && !hasInitialDataRef.current) {
      chartRef.current?.timeScale().fitContent()
      hasInitialDataRef.current = true
    }

    markersRef.current?.setMarkers(markers)
  }, [chartData, markers])

  return (
    <div className="market-chart">
      {loading && (
        <div className="market-chart-message">
          Loading market candles...
        </div>
      )}

      {!loading && error && (
        <div className="market-chart-message market-chart-error">
          {error}
        </div>
      )}

      {!loading && !error && chartData.length === 0 && (
        <div className="market-chart-message">
          No valid candle data is available for {symbol}.
        </div>
      )}

      <div
        ref={containerRef}
        className="market-chart-canvas"
        aria-label={`${symbol} candlestick and volume chart`}
      />

      {!loading && !error && chartData.length > 0 && (
        <div className="market-chart-legend">
          <span><i className="legend-up" /> Bullish</span>
          <span><i className="legend-down" /> Bearish</span>
          <span><i className="legend-volume" /> Volume</span>
          <span><i className="legend-anomaly" /> Anomaly</span>
        </div>
      )}
    </div>
  )
}
