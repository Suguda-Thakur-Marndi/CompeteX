import { useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { agentResearchService } from '@/services/agentResearchService'
import type { AgentResearchCreatePayload, InsightType } from '@/types/agentResearch'

const ACTIVE_STATUSES = new Set(['pending', 'queued', 'running'])

export function useAgentExecutions(organizationId?: string | null, projectId?: string) {
  return useQuery({
    queryKey: [
      'agent-research',
      'list',
      { organizationId: organizationId ?? null, projectId: projectId ?? null },
    ],
    queryFn: () =>
      agentResearchService.listExecutions({
        organizationId: organizationId ?? undefined,
        projectId,
      }),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
    refetchInterval: (query) => {
      const items = query.state.data ?? []
      const hasActive = items.some((item) => ACTIVE_STATUSES.has(item.status))
      return hasActive ? 3000 : false
    },
  })
}

export function useAgentExecutionDetail(researchId: string | null) {
  return useQuery({
    queryKey: ['agent-research', 'detail', researchId],
    queryFn: () => agentResearchService.getExecution(researchId!),
    enabled: Boolean(researchId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status && ACTIVE_STATUSES.has(status) ? 2500 : false
    },
  })
}

export function useAgentActivity(researchId: string | null) {
  return useQuery({
    queryKey: ['agent-research', 'agents', researchId],
    queryFn: () => agentResearchService.getAgentActivity(researchId!),
    enabled: Boolean(researchId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status && ACTIVE_STATUSES.has(status) ? 2000 : false
    },
  })
}

export function useStartAgentResearch() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: AgentResearchCreatePayload) => agentResearchService.startResearch(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['agent-research'] })
    },
  })
}

export function useCancelAgentResearch() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (researchId: string) => agentResearchService.cancelExecution(researchId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['agent-research'] })
    },
  })
}

export function useResumeAgentResearch() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (researchId: string) => agentResearchService.resumeExecution(researchId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['agent-research'] })
    },
  })
}

export function useOrgCompetitors(organizationId?: string | null) {
  return useQuery({
    queryKey: ['agent-research', 'competitors', organizationId ?? null],
    queryFn: () => agentResearchService.listOrgCompetitors(organizationId ?? undefined),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
  })
}

export function useOrgInsights(organizationId?: string | null, insightType?: InsightType) {
  return useQuery({
    queryKey: [
      'agent-research',
      'insights',
      { organizationId: organizationId ?? null, insightType: insightType ?? null },
    ],
    queryFn: () =>
      agentResearchService.listOrgInsights({
        organizationId: organizationId ?? undefined,
        insightType,
      }),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
  })
}

export function useAgentResearchStream(researchId: string | null, isActive: boolean) {
  const queryClient = useQueryClient()

  useEffect(() => {
    if (!researchId || !isActive) return
    const controller = new AbortController()

    void agentResearchService
      .streamExecutionEvents(
        researchId,
        () => {
          void queryClient.invalidateQueries({ queryKey: ['agent-research', 'detail', researchId] })
          void queryClient.invalidateQueries({ queryKey: ['agent-research', 'agents', researchId] })
          void queryClient.invalidateQueries({ queryKey: ['agent-research', 'list'] })
        },
        controller.signal,
      )
      .catch(() => {
        // Fallback polling continues cleanly if SSE disconnects
      })

    return () => {
      controller.abort()
    }
  }, [researchId, isActive, queryClient])
}
