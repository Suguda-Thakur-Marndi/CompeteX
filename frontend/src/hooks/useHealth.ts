import { useQuery } from '@tanstack/react-query'
import { healthService } from '@/services/healthService'

export function useApiHealth() {
  return useQuery({
    queryKey: ['health', 'api'],
    queryFn: healthService.getApiHealth,
    refetchInterval: 30_000,
    retry: 1,
  })
}

export function useDatabaseHealth() {
  return useQuery({
    queryKey: ['health', 'database'],
    queryFn: healthService.getDatabaseHealth,
    refetchInterval: 30_000,
    retry: 1,
  })
}

export function useRedisHealth() {
  return useQuery({
    queryKey: ['health', 'redis'],
    queryFn: healthService.getRedisHealth,
    refetchInterval: 30_000,
    retry: 1,
  })
}
