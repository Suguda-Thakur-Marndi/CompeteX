import { QueryClient } from '@tanstack/react-query'
import { ApiClientError } from '@/services/apiClient'

const NON_RETRYABLE_STATUSES = new Set([400, 401, 403, 404, 409, 413, 415, 422, 429])

export function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  if (failureCount >= 2) {
    return false
  }
  if (error instanceof ApiClientError) {
    if (NON_RETRYABLE_STATUSES.has(error.status)) {
      return false
    }
    return error.status === 0 || error.status === 408 || error.status >= 500
  }
  return failureCount < 1
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 20_000,
        retry: shouldRetryQuery,
        retryDelay: (attemptIndex) => Math.min(4_000, 500 * 2 ** attemptIndex),
        refetchOnWindowFocus: false,
      },
      mutations: {
        retry: false,
      },
    },
  })
}
