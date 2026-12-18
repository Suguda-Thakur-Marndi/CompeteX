import { act, fireEvent, render, screen } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { NetworkStatusBanner } from '@/components/NetworkStatusBanner'
import { validateFrontendEnv } from '@/lib/env'
import { createQueryClient, shouldRetryQuery } from '@/lib/queryClient'
import {
  ApiClientError,
  apiRequest,
  formatFriendlyApiError,
  setUnauthorizedHandler,
} from '@/services/apiClient'

function ThrowingChild({ shouldThrow }: { shouldThrow: boolean }) {
  if (shouldThrow) {
    throw new Error('Synthetic chart failure')
  }
  return <div>Recovered workspace view</div>
}

afterEach(() => {
  vi.restoreAllMocks()
  setUnauthorizedHandler(null)
})

describe('Phase 11 Stage 8 production UX resilience', () => {
  it('validates frontend API base URL configuration safely', () => {
    expect(validateFrontendEnv('https://api.competex.example.com/api/v1/').apiBaseUrl).toBe(
      'https://api.competex.example.com/api/v1',
    )
    expect(validateFrontendEnv('/api/v1').isValid).toBe(true)
    const invalid = validateFrontendEnv('ftp://bad-url')
    expect(invalid.isValid).toBe(false)
    expect(invalid.warnings.length).toBeGreaterThan(0)
  })

  it('catches rendering crashes with ErrorBoundary and recovers on retry', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const { rerender } = render(
      <ErrorBoundary scope="test">
        <ThrowingChild shouldThrow={true} />
      </ErrorBoundary>,
    )
    expect(screen.getByRole('alert')).toBeInTheDocument()
    expect(screen.getByText(/Something went wrong/i)).toBeInTheDocument()

    rerender(
      <ErrorBoundary scope="test">
        <ThrowingChild shouldThrow={false} />
      </ErrorBoundary>,
    )
    fireEvent.click(screen.getByRole('button', { name: /Try Again/i }))
    expect(screen.getByText('Recovered workspace view')).toBeInTheDocument()
    expect(consoleSpy).toHaveBeenCalled()
  })

  it('surfaces offline and reconnected states via NetworkStatusBanner', () => {
    const qc = createQueryClient()
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries').mockResolvedValue()
    render(
      <QueryClientProvider client={qc}>
        <NetworkStatusBanner />
      </QueryClientProvider>,
    )

    act(() => {
      window.dispatchEvent(new Event('offline'))
    })
    expect(screen.getByText(/You appear to be offline/i)).toBeInTheDocument()

    act(() => {
      window.dispatchEvent(new Event('online'))
    })
    expect(screen.getByText(/Connection restored/i)).toBeInTheDocument()
    expect(invalidateSpy).toHaveBeenCalled()
  })

  it('maps API failures to user-friendly errors and enforces retry policy', () => {
    expect(formatFriendlyApiError(429, 'raw', 12)).toMatch(/12s/)
    expect(formatFriendlyApiError(413, 'raw')).toMatch(/too large/i)
    expect(formatFriendlyApiError(503, 'Traceback: stack trace leak')).toMatch(/unexpected error/i)
    expect(formatFriendlyApiError(503, 'Synthesis database unavailable')).toBe(
      'Synthesis database unavailable',
    )
    expect(formatFriendlyApiError(0, undefined)).toMatch(/Network connection failed/i)

    expect(shouldRetryQuery(0, new ApiClientError('unauth', 401))).toBe(false)
    expect(shouldRetryQuery(0, new ApiClientError('forbidden', 403))).toBe(false)
    expect(shouldRetryQuery(0, new ApiClientError('rate', 429))).toBe(false)
    expect(shouldRetryQuery(0, new ApiClientError('server', 503))).toBe(true)
    expect(shouldRetryQuery(1, new ApiClientError('network', 0))).toBe(true)
    expect(shouldRetryQuery(2, new ApiClientError('server', 503))).toBe(false)
  })

  it('triggers unauthorized handler on 401 and converts fetch failure to friendly network error', async () => {
    const unauthSpy = vi.fn()
    setUnauthorizedHandler(unauthSpy)

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'Expired token' } }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    await expect(apiRequest('/auth/me')).rejects.toThrow(/Expired token/i)
    expect(unauthSpy).toHaveBeenCalledTimes(1)

    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(apiRequest('/health', { skipAuth: true })).rejects.toMatchObject({
      status: 0,
      code: 'NETWORK_ERROR',
    })
  })
})
