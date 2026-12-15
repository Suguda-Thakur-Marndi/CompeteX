import { apiRequest } from './apiClient'
import type {
  AnalyticsInsightsResponse,
  CompetitorBenchmarkResponse,
  DataQualityResponse,
  MarketOpportunitiesResponse,
  PricingAnalyticsResponse,
  PricingHistoryResponse,
  ProductComparisonResponse,
  ReviewAnalyticsResponse,
} from '@/types/analytics'

function buildQuery(params: Record<string, string | number | string[] | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, val] of Object.entries(params)) {
    if (val === undefined || val === '') continue
    if (Array.isArray(val)) {
      for (const item of val) {
        if (item) search.append(key, item)
      }
    } else {
      search.set(key, String(val))
    }
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export const analyticsService = {
  getPricing(params: {
    organizationId?: string
    countryCode?: string
    targetCurrency?: string
    productId?: string
    limit?: number
    offset?: number
  }): Promise<PricingAnalyticsResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      target_currency: params.targetCurrency,
      product_id: params.productId,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest<PricingAnalyticsResponse>(`/analytics/pricing${qs}`)
  },

  getPricingHistory(params: {
    organizationId?: string
    productId?: string
    countryCode?: string
    targetCurrency?: string
    limit?: number
  }): Promise<PricingHistoryResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      product_id: params.productId,
      country_code: params.countryCode,
      target_currency: params.targetCurrency,
      limit: params.limit,
    })
    return apiRequest<PricingHistoryResponse>(`/analytics/pricing/history${qs}`)
  },

  getCompetitorBenchmarks(params: {
    organizationId?: string
    countryCode?: string
    targetCurrency?: string
    limit?: number
  }): Promise<CompetitorBenchmarkResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      target_currency: params.targetCurrency,
      limit: params.limit,
    })
    return apiRequest<CompetitorBenchmarkResponse>(`/analytics/competitors${qs}`)
  },

  getReviews(params: {
    organizationId?: string
    countryCode?: string
    productId?: string
    limit?: number
  }): Promise<ReviewAnalyticsResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      product_id: params.productId,
      limit: params.limit,
    })
    return apiRequest<ReviewAnalyticsResponse>(`/analytics/reviews${qs}`)
  },

  getProductComparison(params: {
    organizationId?: string
    productIds?: string[]
    countryCode?: string
    targetCurrency?: string
    limit?: number
  }): Promise<ProductComparisonResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      product_ids: params.productIds,
      country_code: params.countryCode,
      target_currency: params.targetCurrency,
      limit: params.limit,
    })
    return apiRequest<ProductComparisonResponse>(`/analytics/product-comparison${qs}`)
  },

  getOpportunities(params: {
    organizationId?: string
    countryCode?: string
    opportunityType?: string
    targetCurrency?: string
    limit?: number
  }): Promise<MarketOpportunitiesResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      opportunity_type: params.opportunityType,
      target_currency: params.targetCurrency,
      limit: params.limit,
    })
    return apiRequest<MarketOpportunitiesResponse>(`/analytics/opportunities${qs}`)
  },

  getInsights(params: {
    organizationId?: string
    insightType?: string
    countryCode?: string
    limit?: number
  }): Promise<AnalyticsInsightsResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      insight_type: params.insightType,
      country_code: params.countryCode,
      limit: params.limit,
    })
    return apiRequest<AnalyticsInsightsResponse>(`/analytics/insights${qs}`)
  },

  getDataQuality(organizationId?: string): Promise<DataQualityResponse> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<DataQualityResponse>(`/analytics/data-quality${qs}`)
  },

  refreshSnapshots(organizationId: string, targetCurrency?: string): Promise<{ status: string }> {
    const qs = buildQuery({
      organization_id: organizationId,
      target_currency: targetCurrency,
    })
    return apiRequest<{ status: string }>(`/analytics/refresh${qs}`, { method: 'POST' })
  },
}
