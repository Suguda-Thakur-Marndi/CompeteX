import { apiRequest } from './apiClient'
import type { ApiHealth, DependencyHealth } from '@/types/health'

export const healthService = {
  getApiHealth(): Promise<ApiHealth> {
    return apiRequest<ApiHealth>('/health', { skipAuth: true })
  },
  getDatabaseHealth(): Promise<DependencyHealth> {
    return apiRequest<DependencyHealth>('/health/database', { skipAuth: true })
  },
  getRedisHealth(): Promise<DependencyHealth> {
    return apiRequest<DependencyHealth>('/health/redis', { skipAuth: true })
  },
}
