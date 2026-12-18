import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  connectorService,
  type CreateConnectorConfigPayload,
  type UpdateConnectorConfigPayload,
} from '@/services/connectorService'
import type { MatchClassification } from '@/types/connector'

export function useConnectorRegistry(organizationId?: string | null) {
  return useQuery({
    queryKey: ['connectors', 'registry', organizationId ?? null],
    queryFn: () => connectorService.listRegistry(organizationId ?? undefined),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
  })
}

export function useConnectorConfigurations(organizationId?: string | null) {
  return useQuery({
    queryKey: ['connectors', 'configurations', organizationId ?? null],
    queryFn: () => connectorService.listConfigurations(organizationId ?? undefined),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
  })
}

export function useConnectorConfigurationDetail(
  configurationId: string | undefined,
  organizationId?: string | null,
) {
  return useQuery({
    queryKey: ['connectors', 'configuration', configurationId ?? null, organizationId ?? null],
    queryFn: () => connectorService.getConfiguration(configurationId!, organizationId ?? undefined),
    enabled: Boolean(configurationId) && Boolean(organizationId),
  })
}

export function useConnectorHealthHistory(
  configurationId: string | undefined,
  organizationId?: string | null,
) {
  return useQuery({
    queryKey: ['connectors', 'health', configurationId ?? null, organizationId ?? null],
    queryFn: () => connectorService.getHealthHistory(configurationId!, organizationId ?? undefined),
    enabled: Boolean(configurationId) && Boolean(organizationId),
  })
}

export function useConnectorSyncRuns(params?: {
  organizationId?: string | null
  configurationId?: string
}) {
  return useQuery({
    queryKey: [
      'connectors',
      'sync-runs',
      params?.organizationId ?? null,
      params?.configurationId ?? null,
    ],
    queryFn: () =>
      connectorService.listSyncRuns({
        organizationId: params?.organizationId ?? undefined,
        configurationId: params?.configurationId,
      }),
    enabled: params?.organizationId !== undefined ? Boolean(params?.organizationId) : true,
  })
}

export function useGlobalCoverage(organizationId?: string | null) {
  return useQuery({
    queryKey: ['connectors', 'coverage', organizationId ?? null],
    queryFn: () => connectorService.getCoverage(organizationId ?? undefined),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
  })
}

export function useProductMatchReviews(params?: {
  organizationId?: string | null
  reviewStatus?: string
}) {
  return useQuery({
    queryKey: ['connectors', 'product-matches', params?.organizationId ?? null, params?.reviewStatus ?? null],
    queryFn: () =>
      connectorService.listProductMatches({
        organizationId: params?.organizationId ?? undefined,
        reviewStatus: params?.reviewStatus,
      }),
    enabled: params?.organizationId !== undefined ? Boolean(params?.organizationId) : true,
  })
}

export function useCreateConnectorConfig() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: CreateConnectorConfigPayload) =>
      connectorService.createConfiguration(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['connectors'] })
    },
  })
}

export function useUpdateConnectorConfig() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      configurationId,
      payload,
    }: {
      configurationId: string
      payload: UpdateConnectorConfigPayload
    }) => connectorService.updateConfiguration(configurationId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['connectors'] })
    },
  })
}

export function useDeleteConnectorConfig() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      configurationId,
      organizationId,
    }: {
      configurationId: string
      organizationId: string
    }) => connectorService.deleteConfiguration(configurationId, organizationId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['connectors'] })
    },
  })
}

export function useTestConnectorConnection() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      configurationId,
      organizationId,
    }: {
      configurationId: string
      organizationId: string
    }) => connectorService.testConnection(configurationId, organizationId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['connectors'] })
    },
  })
}

export function useTriggerConnectorSync() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (params: {
      configurationId: string
      organizationId: string
      countryCode?: string
      query?: string
      targetUrl?: string
      maxItems?: number
      forceRefresh?: boolean
    }) => connectorService.triggerSync(params),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['connectors'] })
      void qc.invalidateQueries({ queryKey: ['products'] })
    },
  })
}

export function useEvaluateProductMatches() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ organizationId }: { organizationId: string }) =>
      connectorService.evaluateProductMatches(organizationId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['connectors', 'product-matches'] })
    },
  })
}

export function useReviewProductMatch() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (params: {
      matchId: string
      organizationId: string
      reviewStatus: 'approved' | 'rejected' | 'pending_review'
      classification?: MatchClassification
      reviewNote?: string
    }) => connectorService.reviewProductMatch(params),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['connectors', 'product-matches'] })
    },
  })
}
