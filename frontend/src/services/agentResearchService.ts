import { apiRequest, authStorage } from './apiClient'
import type {
  AgentActivityResponse,
  AgentResearchCreatePayload,
  DiscoveredCompetitor,
  InsightType,
  MarketInsight,
  ResearchEvidenceReference,
  ResearchExecution,
  ResearchExecutionDetail,
} from '@/types/agentResearch'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, '') || 'http://localhost:8000/api/v1'

export const agentResearchService = {
  startResearch(payload: AgentResearchCreatePayload): Promise<ResearchExecution> {
    return apiRequest<ResearchExecution>('/agent-research', {
      method: 'POST',
      body: payload,
    })
  },
  listExecutions(params?: {
    organizationId?: string
    projectId?: string
  }): Promise<ResearchExecution[]> {
    const search = new URLSearchParams()
    if (params?.organizationId) search.set('organization_id', params.organizationId)
    if (params?.projectId) search.set('project_id', params.projectId)
    const qs = search.toString()
    return apiRequest<ResearchExecution[]>(`/agent-research${qs ? `?${qs}` : ''}`)
  },
  getExecution(researchId: string): Promise<ResearchExecutionDetail> {
    return apiRequest<ResearchExecutionDetail>(`/agent-research/${researchId}`)
  },
  cancelExecution(researchId: string): Promise<ResearchExecution> {
    return apiRequest<ResearchExecution>(`/agent-research/${researchId}/cancel`, {
      method: 'POST',
    })
  },
  resumeExecution(researchId: string): Promise<ResearchExecution> {
    return apiRequest<ResearchExecution>(`/agent-research/${researchId}/resume`, {
      method: 'POST',
    })
  },
  getAgentActivity(researchId: string): Promise<AgentActivityResponse> {
    return apiRequest<AgentActivityResponse>(`/agent-research/${researchId}/agents`)
  },
  listInsights(researchId: string): Promise<MarketInsight[]> {
    return apiRequest<MarketInsight[]>(`/agent-research/${researchId}/insights`)
  },
  listEvidence(researchId: string): Promise<ResearchEvidenceReference[]> {
    return apiRequest<ResearchEvidenceReference[]>(`/agent-research/${researchId}/evidence`)
  },
  listOrgCompetitors(organizationId?: string): Promise<DiscoveredCompetitor[]> {
    const qs = organizationId ? `?organization_id=${encodeURIComponent(organizationId)}` : ''
    return apiRequest<DiscoveredCompetitor[]>(`/agent-research/competitors${qs}`)
  },
  listOrgInsights(params?: {
    organizationId?: string
    insightType?: InsightType
  }): Promise<MarketInsight[]> {
    const search = new URLSearchParams()
    if (params?.organizationId) search.set('organization_id', params.organizationId)
    if (params?.insightType) search.set('insight_type', params.insightType)
    const qs = search.toString()
    return apiRequest<MarketInsight[]>(`/agent-research/insights${qs ? `?${qs}` : ''}`)
  },
  async streamExecutionEvents(
    researchId: string,
    onMessage: (event: { type: string; data: Record<string, unknown> }) => void,
    signal: AbortSignal,
  ): Promise<void> {
    const token = authStorage.getToken()
    const headers: Record<string, string> = { Accept: 'text/event-stream' }
    if (token) {
      headers.Authorization = `Bearer ${token}`
    }
    const response = await fetch(`${API_BASE_URL}/agent-research/${researchId}/stream`, {
      headers,
      signal,
    })
    if (!response.ok || !response.body) {
      return
    }
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const chunks = buffer.split('\n\n')
      buffer = chunks.pop() ?? ''
      for (const chunk of chunks) {
        const line = chunk
          .split('\n')
          .find((row) => row.startsWith('data:'))
          ?.slice(5)
          .trim()
        if (!line) continue
        try {
          const parsed = JSON.parse(line) as { type: string; data: Record<string, unknown> }
          onMessage(parsed)
        } catch {
          // Ignore malformed keepalive chunks
        }
      }
    }
  },
}
