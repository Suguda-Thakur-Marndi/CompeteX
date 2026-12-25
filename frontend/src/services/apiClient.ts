import { getApiBaseUrl } from '@/lib/env'
import type { ApiErrorPayload } from '@/types/api'

const API_BASE_URL = getApiBaseUrl()
const DEFAULT_TIMEOUT_MS = 30_000

const LEGACY_TOKEN_STORAGE_KEY = 'competex_access_token'
const ORG_STORAGE_KEY = 'competex_active_organization_id'
const CSRF_COOKIE_NAME = 'competex_csrf_token'
const MUTATING_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

let unauthorizedHandler: (() => void) | null = null
let refreshInFlight: Promise<boolean> | null = null

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export function readCsrfCookie(): string | null {
  if (typeof document === 'undefined' || !document.cookie) {
    return null
  }
  const parts = document.cookie.split(';')
  for (const part of parts) {
    const eqIdx = part.indexOf('=')
    if (eqIdx === -1) continue
    const key = part.slice(0, eqIdx).trim()
    if (key === CSRF_COOKIE_NAME) {
      return decodeURIComponent(part.slice(eqIdx + 1).trim())
    }
  }
  return null
}

/**
 * Browser authentication migrated strictly to HttpOnly server-managed cookies.
 * Legacy localStorage JWT keys are actively purged and never written.
 */
export const authStorage = {
  getToken(): string | null {
    return null
  },
  setToken(_token: string): void {
    void _token
    localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY)
  },
  clearToken(): void {
    localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY)
  },
  getActiveOrganizationId(): string | null {
    return localStorage.getItem(ORG_STORAGE_KEY)
  },
  setActiveOrganizationId(organizationId: string): void {
    localStorage.setItem(ORG_STORAGE_KEY, organizationId)
  },
  clearActiveOrganizationId(): void {
    localStorage.removeItem(ORG_STORAGE_KEY)
  },
}

export class ApiClientError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: ApiErrorPayload['error']['details']
  readonly retryAfterSeconds?: number

  constructor(
    message: string,
    status: number,
    code = 'API_ERROR',
    details?: ApiErrorPayload['error']['details'],
    retryAfterSeconds?: number,
  ) {
    super(message)
    this.name = 'ApiClientError'
    this.status = status
    this.code = code
    this.details = details
    this.retryAfterSeconds = retryAfterSeconds
  }
}

export function formatFriendlyApiError(
  status: number,
  serverMessage: string | undefined,
  retryAfterSeconds?: number,
): string {
  const looksUnsafe =
    serverMessage !== undefined &&
    /traceback|stack trace|<html|sqlalchemy|psycopg|syntaxerror/i.test(serverMessage)
  if (serverMessage && !looksUnsafe && status !== 429 && status !== 413) {
    return serverMessage
  }
  if (status === 0) {
    return 'Network connection failed. Check your connection and try again.'
  }
  if (status === 401) {
    return serverMessage || 'Your session has expired. Please sign in again.'
  }
  if (status === 403) {
    return serverMessage || 'You do not have permission to perform this action.'
  }
  if (status === 404) {
    return serverMessage || 'The requested resource could not be found.'
  }
  if (status === 408) {
    return 'The request timed out while waiting for the server. Please retry.'
  }
  if (status === 413) {
    return 'The request payload is too large. Please reduce the input size and try again.'
  }
  if (status === 429) {
    return retryAfterSeconds
      ? `Too many requests. Please wait ${retryAfterSeconds}s and try again.`
      : 'Too many requests. Please wait a moment and try again.'
  }
  if (status >= 500) {
    return 'The server encountered an unexpected error. Please retry shortly.'
  }
  return serverMessage || `Request failed with status ${status}`
}

function generateRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID().replace(/-/g, '')
  }
  return `req_${Date.now()}_${Math.random().toString(16).slice(2, 10)}`
}

async function attemptCookieRefresh(): Promise<boolean> {
  if (refreshInFlight) {
    return refreshInFlight
  }
  refreshInFlight = (async () => {
    try {
      const headers = new Headers({ 'X-Request-ID': generateRequestId() })
      const csrf = readCsrfCookie()
      if (csrf) {
        headers.set('X-CSRF-Token', csrf)
      }
      const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers,
      })
      return res.ok
    } catch {
      return false
    } finally {
      refreshInFlight = null
    }
  })()
  return refreshInFlight
}

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
  skipAuth?: boolean
  timeoutMs?: number
  _retriedRefresh?: boolean
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    body,
    skipAuth = false,
    headers: customHeaders,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal: callerSignal,
    _retriedRefresh = false,
    ...rest
  } = options
  const headers = new Headers(customHeaders)
  const method = (rest.method ?? 'GET').toUpperCase()

  if (body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (!headers.has('X-Request-ID')) {
    headers.set('X-Request-ID', generateRequestId())
  }
  if (MUTATING_METHODS.has(method)) {
    const csrf = readCsrfCookie()
    if (csrf && !headers.has('X-CSRF-Token')) {
      headers.set('X-CSRF-Token', csrf)
    }
  }

  const controller = new AbortController()
  let timedOut = false
  const timeoutId =
    timeoutMs > 0
      ? window.setTimeout(() => {
          timedOut = true
          controller.abort()
        }, timeoutMs)
      : undefined

  const handleCallerAbort = () => controller.abort()
  if (callerSignal) {
    if (callerSignal.aborted) {
      controller.abort()
    } else {
      callerSignal.addEventListener('abort', handleCallerAbort, { once: true })
    }
  }

  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${normalizedPath}`, {
      ...rest,
      method,
      credentials: 'include',
      headers,
      signal: controller.signal,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch (err) {
    if (timeoutId !== undefined) {
      window.clearTimeout(timeoutId)
    }
    if (callerSignal) {
      callerSignal.removeEventListener('abort', handleCallerAbort)
    }
    if (timedOut) {
      throw new ApiClientError(formatFriendlyApiError(408, undefined), 408, 'REQUEST_TIMEOUT')
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    throw new ApiClientError(formatFriendlyApiError(0, undefined), 0, 'NETWORK_ERROR')
  } finally {
    if (timeoutId !== undefined) {
      window.clearTimeout(timeoutId)
    }
    if (callerSignal) {
      callerSignal.removeEventListener('abort', handleCallerAbort)
    }
  }

  if (response.status === 204) {
    return undefined as T
  }

  // Transparent single-flight refresh on 401 when using HttpOnly cookie session
  if (
    response.status === 401 &&
    !skipAuth &&
    !_retriedRefresh &&
    !normalizedPath.startsWith('/auth/refresh') &&
    !normalizedPath.startsWith('/auth/login') &&
    !normalizedPath.startsWith('/auth/register')
  ) {
    const refreshed = await attemptCookieRefresh()
    if (refreshed) {
      return apiRequest<T>(path, { ...options, _retriedRefresh: true })
    }
    unauthorizedHandler?.()
  }

  const contentType = response.headers.get('content-type') || ''
  const isJson = contentType.includes('application/json')
  const payload = isJson ? ((await response.json()) as unknown) : null

  if (!response.ok) {
    if (response.status === 401 && !skipAuth && _retriedRefresh) {
      unauthorizedHandler?.()
    }
    const errBody =
      payload && typeof payload === 'object' && 'error' in payload
        ? (payload as ApiErrorPayload).error
        : null
    const retryHeader = response.headers.get('retry-after')
    const parsedRetry = retryHeader ? Number.parseInt(retryHeader, 10) : NaN
    const retryAfterSeconds = Number.isFinite(parsedRetry) && parsedRetry > 0 ? parsedRetry : undefined
    throw new ApiClientError(
      formatFriendlyApiError(response.status, errBody?.message, retryAfterSeconds),
      response.status,
      errBody?.code || `HTTP_${response.status}`,
      errBody?.details,
      retryAfterSeconds,
    )
  }

  return payload as T
}
