import { apiRequest } from './apiClient'
import type { Market, MarketCreatePayload, MarketUpdatePayload } from '@/types/market'

export const marketService = {
  list(activeOnly = false): Promise<Market[]> {
    const query = activeOnly ? '?active_only=true' : ''
    return apiRequest<Market[]>(`/markets${query}`)
  },
  create(payload: MarketCreatePayload): Promise<Market> {
    return apiRequest<Market>('/markets', {
      method: 'POST',
      body: payload,
    })
  },
  update(marketId: string, payload: MarketUpdatePayload): Promise<Market> {
    return apiRequest<Market>(`/markets/${marketId}`, {
      method: 'PATCH',
      body: payload,
    })
  },
}
