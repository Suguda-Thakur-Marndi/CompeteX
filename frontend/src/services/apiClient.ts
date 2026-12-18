import { getApiBaseUrl } from '@/lib/env'
import type { ApiErrorPayload } from '@/types/api'

const API_BASE_URL = getApiBaseUrl()
const DEFAULT_TIMEOUT_MS = 30_000

const TOKEN_STORAGE_KEY = 'competex_access_token'
const ORG_STORAGE_KEY = 'competex_active_organization_id'

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export const authStorage = {
  getToken(): string | null {
    return localStorage.getItem(TOKEN_STORAGE_KEY)
  },
  setToken(token: string): void {
    localStorage.setItem(TOKEN_STORAGE_KEY, token)
  },
  clearToken(): void {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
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

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
  skipAuth?: boolean
  timeoutMs?: number
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    body,
    skipAuth = false,
    headers: customHeaders,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal: callerSignal,
    ...rest
  } = options
  const headers = new Headers(customHeaders)

  if (body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (!headers.has('X-Request-ID')) {
    headers.set('X-Request-ID', generateRequestId())
  }

  if (!skipAuth) {
    const token = authStorage.getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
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

  const contentType = response.headers.get('content-type') || ''
  const isJson = contentType.includes('application/json')
  const payload = isJson ? ((await response.json()) as unknown) : null

  if (!response.ok) {
    if (response.status === 401 && !skipAuth) {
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
