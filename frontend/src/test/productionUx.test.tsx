import { act, fireEvent, render, screen } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { NetworkStatusBanner } from '@/components/NetworkStatusBanner'
import {
  buildScrubbedErrorPayload,
  initFrontendErrorTracking,
  scrubErrorText,
  validateSentryDsn,
} from '@/lib/errorTracking'
import { validateFrontendEnv } from '@/lib/env'
import { createQueryClient, shouldRetryQuery } from '@/lib/queryClient'
import {
  ApiClientError,
  apiRequest,
  authStorage,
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
  document.cookie = 'competex_csrf_token=; max-age=0; path=/'
})

describe('Phase 11 & 12 production UX, HttpOnly cookies, CSRF & refresh', () => {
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

  it('never persists JWT in localStorage and sends credentials + X-CSRF-Token on mutations', async () => {
    localStorage.setItem('competex_access_token', 'legacy-jwt')
    authStorage.setToken('should-not-store')
    expect(authStorage.getToken()).toBeNull()
    expect(localStorage.getItem('competex_access_token')).toBeNull()

    document.cookie = 'competex_csrf_token=csrf_test_tok_123; path=/'
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    await apiRequest('/projects', { method: 'POST', body: { name: 'Demo' } })
    const [, init] = fetchSpy.mock.calls[0]
    expect(init?.credentials).toBe('include')
    expect((init?.headers as Headers).get('X-CSRF-Token')).toBe('csrf_test_tok_123')
  })

  it('attempts cookie refresh on 401, retries once on success, and fires unauthorized on failure', async () => {
    const unauthSpy = vi.fn()
    setUnauthorizedHandler(unauthSpy)

    // Case A: refresh succeeds -> original request retried transparently
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'Expired token' } }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true }), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ user: { id: 'u1' } }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    const okRes = await apiRequest<{ user: { id: string } }>('/auth/me')
    expect(okRes.user.id).toBe('u1')
    expect(unauthSpy).not.toHaveBeenCalled()

    // Case B: refresh fails -> unauthorized handler fired once
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'Expired token' } }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
    await expect(apiRequest('/auth/me')).rejects.toThrow(/Expired token/i)
    expect(unauthSpy).toHaveBeenCalledTimes(1)

    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(apiRequest('/health', { skipAuth: true })).rejects.toMatchObject({
      status: 0,
      code: 'NETWORK_ERROR',
    })
  })

  it('validates optional VITE_SENTRY_DSN safely and scrubs sensitive error fields', () => {
    expect(validateSentryDsn('').valid).toBe(false)
    expect(validateSentryDsn('not-a-url').valid).toBe(false)
    expect(validateSentryDsn('https://publickey@o1.ingest.sentry.io/42').valid).toBe(true)

    const disabled = initFrontendErrorTracking({ dsn: '', environment: 'staging', release: 'r1' })
    expect(disabled.configured).toBe(false)
    expect(disabled.valid).toBe(false)

    const scrubbed = scrubErrorText(
      'Failed Bearer secret.jwt.tok for alice@example.com with api_key=abc123',
    )
    expect(scrubbed).not.toContain('secret.jwt.tok')
    expect(scrubbed).not.toContain('alice@example.com')
    expect(scrubbed).not.toContain('abc123')

    const payload = buildScrubbedErrorPayload(new Error('Boom alice@example.com'), 'route')
    expect(payload.environment).toBe('staging')
    expect(payload.release).toBe('r1')
    expect(payload.message).not.toContain('alice@example.com')
  })
})
