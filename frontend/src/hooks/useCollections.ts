import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { collectionService } from '@/services/collectionService'
import type { CollectionJobCreatePayload } from '@/types/collection'

export function useSources() {
  return useQuery({
    queryKey: ['sources'],
    queryFn: collectionService.listSources,
  })
}

export function useCollectionJobs(organizationId?: string | null, projectId?: string) {
  return useQuery({
    queryKey: ['collections', { organizationId: organizationId ?? null, projectId: projectId ?? null }],
    queryFn: () =>
      collectionService.listJobs({
        organizationId: organizationId ?? undefined,
        projectId,
      }),
    enabled: organizationId !== undefined ? Boolean(organizationId) : true,
    refetchInterval: (query) => {
      const jobs = query.state.data ?? []
      const hasActive = jobs.some(
        (job) => job.status === 'pending' || job.status === 'queued' || job.status === 'running',
      )
      return hasActive ? 2500 : false
    },
  })
}

export function useCollectionJobDetail(jobId: string | null) {
  return useQuery({
    queryKey: ['collections', 'detail', jobId],
    queryFn: () => collectionService.getJob(jobId!),
    enabled: Boolean(jobId),
  })
}

export function useCreateCollectionJob() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: CollectionJobCreatePayload) => collectionService.createJob(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['collections'] })
      void queryClient.invalidateQueries({ queryKey: ['products'] })
    },
  })
}

export function useCancelCollectionJob() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (jobId: string) => collectionService.cancelJob(jobId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['collections'] })
    },
  })
}

export function useProducts(params?: {
  organizationId?: string | null
  projectId?: string
  marketId?: string
  search?: string
}) {
  return useQuery({
    queryKey: ['products', params ?? {}],
    queryFn: () =>
      collectionService.listProducts({
        organizationId: params?.organizationId ?? undefined,
        projectId: params?.projectId,
        marketId: params?.marketId,
        search: params?.search,
      }),
    enabled: params?.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useProductDetail(productId: string | null) {
  return useQuery({
    queryKey: ['products', 'detail', productId],
    queryFn: () => collectionService.getProduct(productId!),
    enabled: Boolean(productId),
  })
}

export function useProductPrices(productId: string | null, marketId?: string) {
  return useQuery({
    queryKey: ['products', productId, 'prices', marketId ?? null],
    queryFn: () => collectionService.listProductPrices(productId!, marketId),
    enabled: Boolean(productId),
  })
}

export function useProxyHealth(liveProbe = false) {
  return useQuery({
    queryKey: ['proxies', 'health', { liveProbe }],
    queryFn: () => collectionService.getProxyHealth(liveProbe),
  })
}
