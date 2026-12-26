import { getApiBaseUrl } from '@/lib/env'
import { apiRequest } from '@/services/apiClient'
import type {
  CreateExternalResearchPayload,
  ExternalProviderName,
  ExternalProviderSnapshot,
  ExternalResearchJobDetail,
  ExternalResearchJobSummary,
} from '@/types/externalIntelligence'

export const externalIntelligenceService = {
  async getProviderStatus(): Promise<ExternalProviderSnapshot[]> {
    const res = await apiRequest<{ providers: ExternalProviderSnapshot[] }>(
      '/intelligence/providers/status',
    )
    return res.providers
  },

  async probeProvider(
    provider: ExternalProviderName,
    live = false,
    organizationId?: string | null,
  ): Promise<ExternalProviderSnapshot> {
    const params = new URLSearchParams({ live: live ? 'true' : 'false' })
    if (organizationId) {
      params.set('organization_id', organizationId)
    }
    return apiRequest<ExternalProviderSnapshot>(
      `/intelligence/providers/${provider}/health?${params.toString()}`,
      { method: 'POST' },
    )
  },

  async listJobs(organizationId: string): Promise<ExternalResearchJobSummary[]> {
    return apiRequest<ExternalResearchJobSummary[]>(
      `/intelligence/research?organization_id=${encodeURIComponent(organizationId)}`,
    )
  },

  async getJobDetail(jobId: string): Promise<ExternalResearchJobDetail> {
    return apiRequest<ExternalResearchJobDetail>(
      `/intelligence/research/${encodeURIComponent(jobId)}`,
    )
  },

  async createJob(
    payload: CreateExternalResearchPayload,
  ): Promise<ExternalResearchJobSummary> {
    return apiRequest<ExternalResearchJobSummary>('/intelligence/research', {
      method: 'POST',
      body: payload,
    })
  },

  async cancelJob(jobId: string): Promise<ExternalResearchJobSummary> {
    return apiRequest<ExternalResearchJobSummary>(
      `/intelligence/research/${encodeURIComponent(jobId)}/cancel`,
      { method: 'POST' },
    )
  },

  async retryJob(jobId: string): Promise<ExternalResearchJobSummary> {
    return apiRequest<ExternalResearchJobSummary>(
      `/intelligence/research/${encodeURIComponent(jobId)}/retry`,
      { method: 'POST' },
    )
  },

  getExportUrl(jobId: string, format: 'json' | 'markdown' | 'pdf'): string {
    return `${getApiBaseUrl()}/intelligence/research/${encodeURIComponent(jobId)}/export?format=${format}`
  },
}
