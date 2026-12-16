import { fetchAuthSession } from 'aws-amplify/auth'

export type MarketSymbol = 'BTCUSDT' | 'ETHUSDT' | 'SOLUSDT'

export const MARKET_SYMBOLS: MarketSymbol[] = [
  'BTCUSDT',
  'ETHUSDT',
  'SOLUSDT',
]

export type NumericValue = number | string | null

export interface MarketCandle {
  symbol: string
  candle_start: string | null
  open_time: number | string | null
  close_time: number | string | null
  open: NumericValue
  high: NumericValue
  low: NumericValue
  close: NumericValue
  base_volume: NumericValue
  quote_volume: NumericValue
  trade_count: number | null
  version: number | null
}

export interface MarketSummaryEntry {
  available: boolean
  latest_candle: MarketCandle | null
  change_from_previous_candle_percent: NumericValue
}

export interface MarketSummaryResponse {
  generated_at: string
  markets: Record<MarketSymbol, MarketSummaryEntry>
}

export interface MarketCandlesResponse {
  symbol: MarketSymbol
  count: number
  candles: MarketCandle[]
  order: 'ascending' | 'descending'
}

export interface AnomalyEvaluation {
  symbol: string
  candle_start: string | null
  evaluation_status: string | null
  anomaly_count: number
  anomalies: Record<string, unknown>[]
  notification_status: string | null
}

export interface AnomaliesResponse {
  generated_at: string
  count: number
  evaluations: AnomalyEvaluation[]
}

export type ComponentHealth =
  | 'available'
  | 'unknown'
  | 'unavailable'
  | string

export interface SystemHealthResponse {
  status: string
  checked_at: string
  components: {
    dashboard_api: ComponentHealth
    dynamodb: ComponentHealth
    ingestion: ComponentHealth
    evaluation: ComponentHealth
    alert_delivery: ComponentHealth
  }
}

interface APIErrorResponse {
  error?: string
  message?: string
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL

if (!API_BASE_URL) {
  throw new Error('Missing VITE_API_BASE_URL configuration.')
}

const API_TIMEOUT_MS = 15000

async function apiRequest<T>(path: string): Promise<T> {
  const session = await fetchAuthSession()
  const idToken = session.tokens?.idToken?.toString()

  if (!idToken) {
    throw new Error('Your authentication session is unavailable. Please sign in again.')
  }

  const controller = new AbortController()
  const timeout = setTimeout(
    () => controller.abort(),
    API_TIMEOUT_MS,
  )

  try {
    const response = await fetch(
      `${API_BASE_URL}${path}`,
      {
        method: 'GET',
        headers: {
          Authorization: `Bearer ${idToken}`,
          Accept: 'application/json',
        },
        cache: 'no-store',
        signal: controller.signal,
      },
    )

    if (!response.ok) {
      let message = `API request failed with HTTP ${response.status}.`

      try {
        const errorBody = (await response.json()) as APIErrorResponse
        message = errorBody.error ?? errorBody.message ?? message
      } catch {
        // Keep the generic HTTP error if the response is not JSON.
      }

      if (response.status === 401 || response.status === 403) {
        throw new Error(
          'API authorization failed. Please refresh your session and try again.',
        )
      }

      throw new Error(message)
    }

    return (await response.json()) as T
  } catch (error) {
  if (error instanceof Error && error.name === 'AbortError') {
    throw new Error('The API request timed out.', {
      cause: error,
    })
  }

    throw error
  } finally {
    clearTimeout(timeout)
  }
}

export function getMarketSummary(): Promise<MarketSummaryResponse> {
  return apiRequest<MarketSummaryResponse>(
    '/api/market/summary',
  )
}

export function getMarketCandles(
  symbol: MarketSymbol,
  limit = 60,
): Promise<MarketCandlesResponse> {
  const parameters = new URLSearchParams({
    limit: String(limit),
  })

  return apiRequest<MarketCandlesResponse>(
    `/api/market/${encodeURIComponent(symbol)}/candles?${parameters}`,
  )
}

export function getAnomalies(): Promise<AnomaliesResponse> {
  return apiRequest<AnomaliesResponse>(
    '/api/anomalies',
  )
}

export function getSystemHealth(): Promise<SystemHealthResponse> {
  return apiRequest<SystemHealthResponse>(
    '/api/system/health',
  )
}
