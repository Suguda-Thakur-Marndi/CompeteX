import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { projectService } from '@/services/projectService'
import type {
  ProjectStatus,
  ResearchProjectCreatePayload,
  ResearchProjectUpdatePayload,
} from '@/types/project'

export function useProjects(organizationId?: string | null, status?: ProjectStatus) {
  return useQuery({
    queryKey: ['projects', { organizationId: organizationId ?? null, status: status ?? null }],
    queryFn: () =>
      projectService.list({
        organizationId: organizationId ?? undefined,
        status,
      }),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
  })
}

export function useCreateProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: ResearchProjectCreatePayload) => projectService.create(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

export function useUpdateProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      projectId,
      payload,
    }: {
      projectId: string
      payload: ResearchProjectUpdatePayload
    }) => projectService.update(projectId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}

export function useDeleteProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (projectId: string) => projectService.delete(projectId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}
