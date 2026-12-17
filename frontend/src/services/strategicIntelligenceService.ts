import { ApiClientError, apiRequest, authStorage } from './apiClient'
import type {
  CompetitorStrategyProfile,
  CustomerNeedsReport,
  ExecutiveReport,
  PricingStrategyItem,
  ProductPositioningAnalysis,
  RecommendationStatus,
  StrategicOverviewResponse,
  StrategicRecommendation,
} from '@/types/strategicIntelligence'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, '') || 'http://localhost:8000/api/v1'

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '') continue
    search.set(k, String(v))
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export const strategicIntelligenceService = {
  getOverview(params: {
    organizationId?: string
    countryCode?: string
    targetCurrency?: string
    windowDays?: number
    includeAiInterpretation?: boolean
  }): Promise<StrategicOverviewResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      target_currency: params.targetCurrency,
      window_days: params.windowDays,
      include_ai_interpretation: params.includeAiInterpretation,
    })
    return apiRequest<StrategicOverviewResponse>(`/strategic-intelligence/overview${qs}`)
  },

  refresh(payload: {
    organizationId: string
    countryCode?: string
    targetCurrency?: string
    windowDays?: number
    includeAiInterpretation?: boolean
  }): Promise<StrategicOverviewResponse> {
    return apiRequest<StrategicOverviewResponse>('/strategic-intelligence/refresh', {
      method: 'POST',
      body: {
        organization_id: payload.organizationId,
        country_code: payload.countryCode || null,
        target_currency: payload.targetCurrency || null,
        window_days: payload.windowDays ?? 30,
        include_ai_interpretation: payload.includeAiInterpretation ?? true,
      },
    })
  },

  getCompetitors(params: {
    organizationId?: string
    countryCode?: string
    targetCurrency?: string
    windowDays?: number
  }): Promise<{
    organization_id: string | null
    total_count: number
    profiles: CompetitorStrategyProfile[]
  }> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      target_currency: params.targetCurrency,
      window_days: params.windowDays,
    })
    return apiRequest(`/strategic-intelligence/competitors${qs}`)
  },

  getPricingStrategies(params: {
    organizationId?: string
    countryCode?: string
    targetCurrency?: string
    strategyType?: string
    windowDays?: number
  }): Promise<{
    organization_id: string | null
    total_count: number
    strategies: PricingStrategyItem[]
  }> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      target_currency: params.targetCurrency,
      strategy_type: params.strategyType,
      window_days: params.windowDays,
    })
    return apiRequest(`/strategic-intelligence/pricing-strategies${qs}`)
  },

  getProductPositioning(params: {
    organizationId?: string
    countryCode?: string
    targetCurrency?: string
    windowDays?: number
  }): Promise<{
    organization_id: string | null
    total_count: number
    analyses: ProductPositioningAnalysis[]
  }> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      target_currency: params.targetCurrency,
      window_days: params.windowDays,
    })
    return apiRequest(`/strategic-intelligence/product-positioning${qs}`)
  },

  getCustomerNeeds(params: {
    organizationId?: string
    countryCode?: string
    productId?: string
  }): Promise<CustomerNeedsReport> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      country_code: params.countryCode,
      product_id: params.productId,
    })
    return apiRequest<CustomerNeedsReport>(`/strategic-intelligence/customer-needs${qs}`)
  },

  listRecommendations(params: {
    organizationId?: string
    category?: string
    priority?: string
    status?: string
    countryCode?: string
  }): Promise<{
    organization_id: string | null
    analysis_run_id: string | null
    total_count: number
    recommendations: StrategicRecommendation[]
  }> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      category: params.category,
      priority: params.priority,
      status: params.status,
      country_code: params.countryCode,
    })
    return apiRequest(`/strategic-intelligence/recommendations${qs}`)
  },

  triageRecommendation(params: {
    recommendationId: string
    organizationId?: string
    status: RecommendationStatus
    reviewNote?: string
  }): Promise<StrategicRecommendation> {
    const qs = buildQuery({ organization_id: params.organizationId })
    return apiRequest<StrategicRecommendation>(
      `/strategic-intelligence/recommendations/${params.recommendationId}${qs}`,
      {
        method: 'PATCH',
        body: {
          status: params.status,
          review_note: params.reviewNote ?? null,
        },
      },
    )
  },

  listReports(params: {
    organizationId?: string
  }): Promise<{
    organization_id: string | null
    total_count: number
    reports: ExecutiveReport[]
  }> {
    const qs = buildQuery({ organization_id: params.organizationId })
    return apiRequest(`/strategic-intelligence/reports${qs}`)
  },

  createReport(payload: {
    organizationId: string
    title?: string
    reportType?: 'executive_strategy' | 'pricing_brief' | 'competitor_brief' | 'product_gap_brief'
    countryCode?: string
    targetCurrency?: string
    windowDays?: number
    includeAiInterpretation?: boolean
  }): Promise<ExecutiveReport> {
    return apiRequest<ExecutiveReport>('/strategic-intelligence/reports', {
      method: 'POST',
      body: {
        organization_id: payload.organizationId,
        title: payload.title || null,
        report_type: payload.reportType ?? 'executive_strategy',
        country_code: payload.countryCode || null,
        target_currency: payload.targetCurrency || null,
        window_days: payload.windowDays ?? 30,
        include_ai_interpretation: payload.includeAiInterpretation ?? true,
      },
    })
  },

  getReport(params: { reportId: string; organizationId?: string }): Promise<ExecutiveReport> {
    const qs = buildQuery({ organization_id: params.organizationId })
    return apiRequest<ExecutiveReport>(`/strategic-intelligence/reports/${params.reportId}${qs}`)
  },

  async exportReportBlob(params: {
    reportId: string
    organizationId?: string
    format: 'markdown' | 'html' | 'json' | 'pdf'
  }): Promise<Blob> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      format: params.format,
    })
    const headers = new Headers()
    const token = authStorage.getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }
    const response = await fetch(
      `${API_BASE_URL}/strategic-intelligence/reports/${params.reportId}/export${qs}`,
      { headers },
    )
    if (!response.ok) {
      throw new ApiClientError('Failed to export executive report', response.status)
    }
    return response.blob()
  },

  async downloadReport(params: {
    reportId: string
    organizationId?: string
    format: 'markdown' | 'html' | 'json' | 'pdf'
  }): Promise<void> {
    const blob = await this.exportReportBlob(params)
    const ext = params.format === 'markdown' ? 'md' : params.format
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `competex-report-${params.reportId.slice(0, 8)}.${ext}`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  },
}
