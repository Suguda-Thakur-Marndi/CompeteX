import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { externalIntelligenceService } from '@/services/externalIntelligenceService'
import type {
  CreateExternalResearchPayload,
  ExternalProviderName,
} from '@/types/externalIntelligence'

export function useExternalProviderStatus() {
  return useQuery({
    queryKey: ['external-intelligence', 'providers'],
    queryFn: () => externalIntelligenceService.getProviderStatus(),
    staleTime: 30_000,
  })
}

export function useProbeExternalProvider() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ provider, live }: { provider: ExternalProviderName; live?: boolean }) =>
      externalIntelligenceService.probeProvider(provider, live ?? false),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['external-intelligence', 'providers'] })
    },
  })
}

export function useExternalResearchJobs(organizationId: string | null | undefined) {
  return useQuery({
    queryKey: ['external-intelligence', 'jobs', organizationId],
    queryFn: () => externalIntelligenceService.listJobs(organizationId as string),
    enabled: Boolean(organizationId),
    refetchInterval: (query) => {
      const items = query.state.data ?? []
      const hasActive = items.some((j) => j.status === 'queued' || j.status === 'running')
      return hasActive ? 3000 : false
    },
  })
}

export function useExternalResearchJobDetail(jobId: string | null) {
  return useQuery({
    queryKey: ['external-intelligence', 'job', jobId],
    queryFn: () => externalIntelligenceService.getJobDetail(jobId as string),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const st = query.state.data?.status
      return st === 'queued' || st === 'running' ? 3000 : false
    },
  })
}

export function useCreateExternalResearchJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: CreateExternalResearchPayload) =>
      externalIntelligenceService.createJob(payload),
    onSuccess: (_data, vars) => {
      void qc.invalidateQueries({
        queryKey: ['external-intelligence', 'jobs', vars.organization_id],
      })
    },
  })
}

export function useCancelExternalResearchJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (jobId: string) => externalIntelligenceService.cancelJob(jobId),
    onSuccess: (data) => {
      void qc.invalidateQueries({
        queryKey: ['external-intelligence', 'jobs', data.organization_id],
      })
      void qc.invalidateQueries({ queryKey: ['external-intelligence', 'job', data.id] })
    },
  })
}

export function useRetryExternalResearchJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (jobId: string) => externalIntelligenceService.retryJob(jobId),
    onSuccess: (data) => {
      void qc.invalidateQueries({
        queryKey: ['external-intelligence', 'jobs', data.organization_id],
      })
      void qc.invalidateQueries({ queryKey: ['external-intelligence', 'job', data.id] })
    },
  })
}
