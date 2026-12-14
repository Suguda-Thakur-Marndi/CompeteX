import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { authService } from '@/services/authService'
import { organizationService } from '@/services/organizationService'
import type { OrganizationRole } from '@/types/organization'
import { useAuth } from './useAuth'

export function useOrganizationMembers(organizationId: string | null) {
  return useQuery({
    queryKey: ['organizations', organizationId, 'members'],
    queryFn: () => organizationService.listMembers(organizationId!),
    enabled: Boolean(organizationId),
  })
}

export function useCreateOrganization() {
  const { refreshSession, setActiveOrganizationId } = useAuth()
  return useMutation({
    mutationFn: (name: string) => organizationService.create(name),
    onSuccess: async (created) => {
      setActiveOrganizationId(created.id)
      await refreshSession()
    },
  })
}

export function useAddOrganizationMember(organizationId: string | null) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      email,
      role,
    }: {
      email: string
      role: Exclude<OrganizationRole, 'owner'>
    }) => organizationService.addMember(organizationId!, email, role),
    onSuccess: () => {
      if (organizationId) {
        void queryClient.invalidateQueries({
          queryKey: ['organizations', organizationId, 'members'],
        })
      }
    },
  })
}

export function useUpdateProfile() {
  const { refreshSession } = useAuth()
  return useMutation({
    mutationFn: (fullName: string) => authService.updateProfile(fullName),
    onSuccess: async () => {
      await refreshSession()
    },
  })
}
