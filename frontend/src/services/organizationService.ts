import { apiRequest } from './apiClient'
import type {
  OrganizationMember,
  OrganizationRole,
  OrganizationSummary,
} from '@/types/organization'

export const organizationService = {
  list(): Promise<OrganizationSummary[]> {
    return apiRequest<OrganizationSummary[]>('/organizations')
  },
  create(name: string): Promise<OrganizationSummary> {
    return apiRequest<OrganizationSummary>('/organizations', {
      method: 'POST',
      body: { name },
    })
  },
  listMembers(organizationId: string): Promise<OrganizationMember[]> {
    return apiRequest<OrganizationMember[]>(`/organizations/${organizationId}/members`)
  },
  addMember(
    organizationId: string,
    email: string,
    role: Exclude<OrganizationRole, 'owner'>,
  ): Promise<OrganizationMember> {
    return apiRequest<OrganizationMember>(`/organizations/${organizationId}/members`, {
      method: 'POST',
      body: { email, role },
    })
  },
}
