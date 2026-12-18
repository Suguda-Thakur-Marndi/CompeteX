import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { forecastingService } from '@/services/forecastingService'
import type { AnomalyStatus } from '@/types/forecasting'

export function useForecastOverview(organizationId?: string | null) {
  return useQuery({
    queryKey: ['forecasting', 'overview', organizationId ?? null],
    queryFn: () => forecastingService.getOverview(organizationId ?? undefined),
    enabled: Boolean(organizationId),
  })
}

export function useForecastEligibility(organizationId?: string | null) {
  return useQuery({
    queryKey: ['forecasting', 'eligibility', organizationId ?? null],
    queryFn: () => forecastingService.listEligibility(organizationId ?? undefined),
    enabled: Boolean(organizationId),
  })
}

export function useProductForecastEligibility(
  productId: string | undefined,
  organizationId?: string | null,
  targetCurrency?: string,
) {
  return useQuery({
    queryKey: [
      'forecasting',
      'eligibility',
      'product',
      productId ?? null,
      organizationId ?? null,
      targetCurrency ?? 'native',
    ],
    queryFn: () =>
      forecastingService.getProductEligibility(
        productId!,
        organizationId ?? undefined,
        targetCurrency,
      ),
    enabled: Boolean(productId) && Boolean(organizationId),
  })
}

export function useForecastRuns(organizationId?: string | null, productId?: string) {
  return useQuery({
    queryKey: ['forecasting', 'runs', organizationId ?? null, productId ?? null],
    queryFn: () => forecastingService.listForecasts(organizationId ?? undefined, productId),
    enabled: Boolean(organizationId),
  })
}

export function useForecastModels(organizationId?: string | null) {
  return useQuery({
    queryKey: ['forecasting', 'models', organizationId ?? null],
    queryFn: () => forecastingService.listModels(organizationId ?? undefined),
    enabled: Boolean(organizationId),
  })
}

export function useForecastBacktests(organizationId?: string | null, productId?: string) {
  return useQuery({
    queryKey: ['forecasting', 'backtests', organizationId ?? null, productId ?? null],
    queryFn: () => forecastingService.listBacktests(organizationId ?? undefined, productId),
    enabled: Boolean(organizationId),
  })
}

export function useMarketAnomalies(params: {
  organizationId?: string | null
  status?: string
  severity?: string
}) {
  return useQuery({
    queryKey: [
      'forecasting',
      'anomalies',
      params.organizationId ?? null,
      params.status ?? 'all',
      params.severity ?? 'all',
    ],
    queryFn: () =>
      forecastingService.listAnomalies({
        organizationId: params.organizationId ?? undefined,
        status: params.status === 'all' ? undefined : params.status,
        severity: params.severity === 'all' ? undefined : params.severity,
      }),
    enabled: Boolean(params.organizationId),
  })
}

export function usePriceTrends(organizationId?: string | null) {
  return useQuery({
    queryKey: ['forecasting', 'trends', 'prices', organizationId ?? null],
    queryFn: () => forecastingService.getPriceTrends(organizationId ?? undefined),
    enabled: Boolean(organizationId),
  })
}

export function useCompetitorTrends(organizationId?: string | null) {
  return useQuery({
    queryKey: ['forecasting', 'trends', 'competitors', organizationId ?? null],
    queryFn: () => forecastingService.getCompetitorTrends(organizationId ?? undefined),
    enabled: Boolean(organizationId),
  })
}

export function useDiscountTrends(organizationId?: string | null) {
  return useQuery({
    queryKey: ['forecasting', 'trends', 'discounts', organizationId ?? null],
    queryFn: () => forecastingService.getDiscountTrends(organizationId ?? undefined),
    enabled: Boolean(organizationId),
  })
}

export function useAvailabilityTrends(organizationId?: string | null) {
  return useQuery({
    queryKey: ['forecasting', 'trends', 'availability', organizationId ?? null],
    queryFn: () => forecastingService.getAvailabilityTrends(organizationId ?? undefined),
    enabled: Boolean(organizationId),
  })
}

export function useCreateForecast() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: forecastingService.createForecast,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['forecasting'] })
    },
  })
}

export function useCreateBacktest() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: forecastingService.createBacktest,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['forecasting'] })
    },
  })
}

export function useScanAnomalies() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (organizationId?: string) => forecastingService.scanAnomalies(organizationId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['forecasting'] })
    },
  })
}

export function useUpdateAnomalyStatus() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      anomalyId,
      organizationId,
      status,
      resolutionNote,
    }: {
      anomalyId: string
      organizationId?: string
      status: AnomalyStatus
      resolutionNote?: string
    }) =>
      forecastingService.updateAnomalyStatus(anomalyId, {
        organization_id: organizationId,
        status,
        resolution_note: resolutionNote,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['forecasting'] })
    },
  })
}
