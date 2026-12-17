import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { strategicIntelligenceService } from '@/services/strategicIntelligenceService'
import type { RecommendationStatus } from '@/types/strategicIntelligence'

export function useStrategicOverview(params: {
  organizationId?: string | null
  countryCode?: string
  targetCurrency?: string
  windowDays?: number
}) {
  return useQuery({
    queryKey: ['strategic', 'overview', params],
    queryFn: () =>
      strategicIntelligenceService.getOverview({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        targetCurrency: params.targetCurrency,
        windowDays: params.windowDays,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useCompetitorStrategies(params: {
  organizationId?: string | null
  countryCode?: string
  targetCurrency?: string
  windowDays?: number
}) {
  return useQuery({
    queryKey: ['strategic', 'competitors', params],
    queryFn: () =>
      strategicIntelligenceService.getCompetitors({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        targetCurrency: params.targetCurrency,
        windowDays: params.windowDays,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function usePricingStrategies(params: {
  organizationId?: string | null
  countryCode?: string
  targetCurrency?: string
  strategyType?: string
  windowDays?: number
}) {
  return useQuery({
    queryKey: ['strategic', 'pricing-strategies', params],
    queryFn: () =>
      strategicIntelligenceService.getPricingStrategies({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        targetCurrency: params.targetCurrency,
        strategyType: params.strategyType,
        windowDays: params.windowDays,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useProductPositioning(params: {
  organizationId?: string | null
  countryCode?: string
  targetCurrency?: string
  windowDays?: number
}) {
  return useQuery({
    queryKey: ['strategic', 'product-positioning', params],
    queryFn: () =>
      strategicIntelligenceService.getProductPositioning({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        targetCurrency: params.targetCurrency,
        windowDays: params.windowDays,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useCustomerNeeds(params: {
  organizationId?: string | null
  countryCode?: string
  productId?: string
}) {
  return useQuery({
    queryKey: ['strategic', 'customer-needs', params],
    queryFn: () =>
      strategicIntelligenceService.getCustomerNeeds({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        productId: params.productId,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useStrategicRecommendations(params: {
  organizationId?: string | null
  category?: string
  priority?: string
  status?: string
  countryCode?: string
}) {
  return useQuery({
    queryKey: ['strategic', 'recommendations', params],
    queryFn: () =>
      strategicIntelligenceService.listRecommendations({
        organizationId: params.organizationId ?? undefined,
        category: params.category,
        priority: params.priority,
        status: params.status,
        countryCode: params.countryCode,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useRefreshStrategy() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: {
      organizationId: string
      countryCode?: string
      targetCurrency?: string
      windowDays?: number
      includeAiInterpretation?: boolean
    }) => strategicIntelligenceService.refresh(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['strategic'] })
    },
  })
}

export function useTriageRecommendation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: {
      recommendationId: string
      organizationId?: string
      status: RecommendationStatus
      reviewNote?: string
    }) => strategicIntelligenceService.triageRecommendation(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['strategic', 'recommendations'] })
      void queryClient.invalidateQueries({ queryKey: ['strategic', 'overview'] })
    },
  })
}

export function useExecutiveReports(params: { organizationId?: string | null }) {
  return useQuery({
    queryKey: ['strategic', 'reports', params.organizationId],
    queryFn: () =>
      strategicIntelligenceService.listReports({
        organizationId: params.organizationId ?? undefined,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useExecutiveReportDetail(params: {
  reportId: string
  organizationId?: string | null
}) {
  return useQuery({
    queryKey: ['strategic', 'report', params.reportId, params.organizationId],
    queryFn: () =>
      strategicIntelligenceService.getReport({
        reportId: params.reportId,
        organizationId: params.organizationId ?? undefined,
      }),
    enabled:
      Boolean(params.reportId) &&
      (params.organizationId !== undefined ? Boolean(params.organizationId) : true),
  })
}

export function useCreateExecutiveReport() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: {
      organizationId: string
      title?: string
      reportType?: 'executive_strategy' | 'pricing_brief' | 'competitor_brief' | 'product_gap_brief'
      countryCode?: string
      targetCurrency?: string
      windowDays?: number
      includeAiInterpretation?: boolean
    }) => strategicIntelligenceService.createReport(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['strategic', 'reports'] })
    },
  })
}
