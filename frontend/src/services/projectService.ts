import { apiRequest } from './apiClient'
import type {
  ProjectStatus,
  ResearchProject,
  ResearchProjectCreatePayload,
  ResearchProjectUpdatePayload,
} from '@/types/project'

export const projectService = {
  list(params?: { organizationId?: string; status?: ProjectStatus }): Promise<ResearchProject[]> {
    const search = new URLSearchParams()
    if (params?.organizationId) {
      search.set('organization_id', params.organizationId)
    }
    if (params?.status) {
      search.set('status', params.status)
    }
    const query = search.toString()
    return apiRequest<ResearchProject[]>(`/projects${query ? `?${query}` : ''}`)
  },
  create(payload: ResearchProjectCreatePayload): Promise<ResearchProject> {
    return apiRequest<ResearchProject>('/projects', {
      method: 'POST',
      body: payload,
    })
  },
  update(projectId: string, payload: ResearchProjectUpdatePayload): Promise<ResearchProject> {
    return apiRequest<ResearchProject>(`/projects/${projectId}`, {
      method: 'PATCH',
      body: payload,
    })
  },
  delete(projectId: string): Promise<void> {
    return apiRequest<void>(`/projects/${projectId}`, {
      method: 'DELETE',
    })
  },
}
