import { apiRequest } from './apiClient'
import type {
  AnomalyStatus,
  AvailabilityTrendsResponse,
  BacktestRunResult,
  CompetitorTrendItem,
  DiscountTrendsResponse,
  EligibilityProduct,
  EligibilitySummary,
  ForecastEvaluation,
  ForecastModelSpec,
  ForecastOverview,
  ForecastRun,
  MarketAnomaly,
  PriceTrendItem,
} from '@/types/forecasting'

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '') continue
    search.set(k, String(v))
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export const forecastingService = {
  getOverview(organizationId?: string): Promise<ForecastOverview> {
    return apiRequest<ForecastOverview>(
      `/forecasting/overview${buildQuery({ organization_id: organizationId })}`,
    )
  },

  listEligibility(organizationId?: string, limit = 20): Promise<EligibilitySummary> {
    return apiRequest<EligibilitySummary>(
      `/forecasting/eligibility${buildQuery({ organization_id: organizationId, limit })}`,
    )
  },

  getProductEligibility(
    productId: string,
    organizationId?: string,
    targetCurrency?: string,
  ): Promise<EligibilityProduct> {
    return apiRequest<EligibilityProduct>(
      `/forecasting/eligibility/${productId}${buildQuery({
        organization_id: organizationId,
        target_currency: targetCurrency,
      })}`,
    )
  },

  createForecast(payload: {
    organization_id: string
    product_id: string
    horizon_days: number
    window_days?: number
    model_key?: string | null
    target_currency?: string | null
    fx_fallback_policy?: 'strict' | 'prior_available'
    include_ai_explanation?: boolean
  }): Promise<ForecastRun> {
    return apiRequest<ForecastRun>('/forecasting/forecasts', {
      method: 'POST',
      body: payload,
    })
  },

  listForecasts(organizationId?: string, productId?: string): Promise<ForecastRun[]> {
    return apiRequest<ForecastRun[]>(
      `/forecasting/forecasts${buildQuery({
        organization_id: organizationId,
        product_id: productId,
      })}`,
    )
  },

  cancelForecast(forecastId: string, organizationId?: string): Promise<ForecastRun> {
    return apiRequest<ForecastRun>(
      `/forecasting/forecasts/${forecastId}/cancel${buildQuery({ organization_id: organizationId })}`,
      { method: 'POST' },
    )
  },

  buildSimulationSeed(
    forecastId: string,
    organizationId?: string,
  ): Promise<Record<string, unknown>> {
    return apiRequest<Record<string, unknown>>(
      `/forecasting/forecasts/${forecastId}/to-simulation-assumption${buildQuery({
        organization_id: organizationId,
      })}`,
      { method: 'POST' },
    )
  },

  listModels(organizationId?: string): Promise<ForecastModelSpec[]> {
    return apiRequest<ForecastModelSpec[]>(
      `/forecasting/models${buildQuery({ organization_id: organizationId })}`,
    )
  },

  listBacktests(organizationId?: string, productId?: string): Promise<ForecastEvaluation[]> {
    return apiRequest<ForecastEvaluation[]>(
      `/forecasting/backtests${buildQuery({
        organization_id: organizationId,
        product_id: productId,
      })}`,
    )
  },

  createBacktest(payload: {
    organization_id: string
    product_id: string
    model_key?: string
    eval_horizon?: number
    target_currency?: string
  }): Promise<BacktestRunResult> {
    return apiRequest<BacktestRunResult>('/forecasting/backtests', {
      method: 'POST',
      body: payload,
    })
  },

  listAnomalies(params?: {
    organizationId?: string
    status?: string
    severity?: string
  }): Promise<MarketAnomaly[]> {
    return apiRequest<MarketAnomaly[]>(
      `/forecasting/anomalies${buildQuery({
        organization_id: params?.organizationId,
        status: params?.status,
        severity: params?.severity,
      })}`,
    )
  },

  scanAnomalies(organizationId?: string): Promise<MarketAnomaly[]> {
    return apiRequest<MarketAnomaly[]>(
      `/forecasting/anomalies/scan${buildQuery({ organization_id: organizationId })}`,
      { method: 'POST' },
    )
  },

  updateAnomalyStatus(
    anomalyId: string,
    payload: { organization_id?: string; status: AnomalyStatus; resolution_note?: string },
  ): Promise<MarketAnomaly> {
    return apiRequest<MarketAnomaly>(`/forecasting/anomalies/${anomalyId}/status`, {
      method: 'PATCH',
      body: payload,
    })
  },

  getPriceTrends(
    organizationId?: string,
  ): Promise<{ items: PriceTrendItem[]; methodology: string }> {
    return apiRequest<{ items: PriceTrendItem[]; methodology: string }>(
      `/forecasting/trends/prices${buildQuery({ organization_id: organizationId })}`,
    )
  },

  getCompetitorTrends(organizationId?: string): Promise<{
    competitors: CompetitorTrendItem[]
    validated_match_groups_count: number
    methodology: string
  }> {
    return apiRequest(
      `/forecasting/trends/competitors${buildQuery({ organization_id: organizationId })}`,
    )
  },

  getDiscountTrends(organizationId?: string): Promise<DiscountTrendsResponse> {
    return apiRequest<DiscountTrendsResponse>(
      `/forecasting/trends/discounts${buildQuery({ organization_id: organizationId })}`,
    )
  },

  getAvailabilityTrends(organizationId?: string): Promise<AvailabilityTrendsResponse> {
    return apiRequest<AvailabilityTrendsResponse>(
      `/forecasting/trends/availability${buildQuery({ organization_id: organizationId })}`,
    )
  },
}
