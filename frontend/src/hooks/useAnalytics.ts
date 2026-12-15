import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { analyticsService } from '@/services/analyticsService'

export function usePricingAnalytics(params: {
  organizationId?: string | null
  countryCode?: string
  targetCurrency?: string
  productId?: string
}) {
  return useQuery({
    queryKey: ['analytics', 'pricing', params],
    queryFn: () =>
      analyticsService.getPricing({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        targetCurrency: params.targetCurrency,
        productId: params.productId,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function usePricingHistory(params: {
  organizationId?: string | null
  productId?: string
  countryCode?: string
  targetCurrency?: string
}) {
  return useQuery({
    queryKey: ['analytics', 'pricing-history', params],
    queryFn: () =>
      analyticsService.getPricingHistory({
        organizationId: params.organizationId ?? undefined,
        productId: params.productId,
        countryCode: params.countryCode,
        targetCurrency: params.targetCurrency,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useCompetitorBenchmarks(params: {
  organizationId?: string | null
  countryCode?: string
  targetCurrency?: string
}) {
  return useQuery({
    queryKey: ['analytics', 'competitors', params],
    queryFn: () =>
      analyticsService.getCompetitorBenchmarks({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        targetCurrency: params.targetCurrency,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useReviewAnalytics(params: {
  organizationId?: string | null
  countryCode?: string
  productId?: string
}) {
  return useQuery({
    queryKey: ['analytics', 'reviews', params],
    queryFn: () =>
      analyticsService.getReviews({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        productId: params.productId,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useProductComparisons(params: {
  organizationId?: string | null
  productIds?: string[]
  countryCode?: string
  targetCurrency?: string
}) {
  return useQuery({
    queryKey: ['analytics', 'product-comparison', params],
    queryFn: () =>
      analyticsService.getProductComparison({
        organizationId: params.organizationId ?? undefined,
        productIds: params.productIds,
        countryCode: params.countryCode,
        targetCurrency: params.targetCurrency,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useMarketOpportunities(params: {
  organizationId?: string | null
  countryCode?: string
  opportunityType?: string
  targetCurrency?: string
}) {
  return useQuery({
    queryKey: ['analytics', 'opportunities', params],
    queryFn: () =>
      analyticsService.getOpportunities({
        organizationId: params.organizationId ?? undefined,
        countryCode: params.countryCode,
        opportunityType: params.opportunityType,
        targetCurrency: params.targetCurrency,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useAnalyticsInsights(params: {
  organizationId?: string | null
  insightType?: string
  countryCode?: string
}) {
  return useQuery({
    queryKey: ['analytics', 'insights', params],
    queryFn: () =>
      analyticsService.getInsights({
        organizationId: params.organizationId ?? undefined,
        insightType: params.insightType,
        countryCode: params.countryCode,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useDataQuality(organizationId?: string | null) {
  return useQuery({
    queryKey: ['analytics', 'data-quality', organizationId ?? null],
    queryFn: () => analyticsService.getDataQuality(organizationId ?? undefined),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
  })
}

export function useRefreshAnalytics() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (params: { organizationId: string; targetCurrency?: string }) =>
      analyticsService.refreshSnapshots(params.organizationId, params.targetCurrency),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['analytics'] })
    },
  })
}
