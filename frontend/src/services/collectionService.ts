import { apiRequest } from './apiClient'
import type {
  CollectionJob,
  CollectionJobCreatePayload,
  CollectionJobDetail,
  PriceObservation,
  Product,
  ProductDetail,
  ProxyHealthStatus,
  ResearchSource,
} from '@/types/collection'

export const collectionService = {
  listSources(): Promise<ResearchSource[]> {
    return apiRequest<ResearchSource[]>('/sources')
  },
  listJobs(params?: { organizationId?: string; projectId?: string }): Promise<CollectionJob[]> {
    const search = new URLSearchParams()
    if (params?.organizationId) search.set('organization_id', params.organizationId)
    if (params?.projectId) search.set('project_id', params.projectId)
    const qs = search.toString()
    return apiRequest<CollectionJob[]>(`/collections${qs ? `?${qs}` : ''}`)
  },
  getJob(jobId: string): Promise<CollectionJobDetail> {
    return apiRequest<CollectionJobDetail>(`/collections/${jobId}`)
  },
  createJob(payload: CollectionJobCreatePayload): Promise<CollectionJob> {
    return apiRequest<CollectionJob>('/collections', {
      method: 'POST',
      body: payload,
    })
  },
  cancelJob(jobId: string): Promise<CollectionJob> {
    return apiRequest<CollectionJob>(`/collections/${jobId}/cancel`, {
      method: 'POST',
    })
  },
  listProducts(params?: {
    organizationId?: string
    projectId?: string
    marketId?: string
    search?: string
  }): Promise<Product[]> {
    const search = new URLSearchParams()
    if (params?.organizationId) search.set('organization_id', params.organizationId)
    if (params?.projectId) search.set('project_id', params.projectId)
    if (params?.marketId) search.set('market_id', params.marketId)
    if (params?.search) search.set('search', params.search)
    const qs = search.toString()
    return apiRequest<Product[]>(`/products${qs ? `?${qs}` : ''}`)
  },
  getProduct(productId: string): Promise<ProductDetail> {
    return apiRequest<ProductDetail>(`/products/${productId}`)
  },
  listProductPrices(productId: string, marketId?: string): Promise<PriceObservation[]> {
    const qs = marketId ? `?market_id=${encodeURIComponent(marketId)}` : ''
    return apiRequest<PriceObservation[]>(`/products/${productId}/prices${qs}`)
  },
  getProxyHealth(liveProbe = false, countryCode?: string): Promise<ProxyHealthStatus> {
    const search = new URLSearchParams()
    if (liveProbe) search.set('live_probe', 'true')
    if (countryCode) search.set('country_code', countryCode)
    const qs = search.toString()
    return apiRequest<ProxyHealthStatus>(`/proxies/health${qs ? `?${qs}` : ''}`)
  },
}
