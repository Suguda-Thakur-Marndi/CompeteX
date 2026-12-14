import type { ApiErrorPayload } from '@/types/api'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, '') || 'http://localhost:8000/api/v1'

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

  constructor(
    message: string,
    status: number,
    code = 'API_ERROR',
    details?: ApiErrorPayload['error']['details'],
  ) {
    super(message)
    this.name = 'ApiClientError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
  skipAuth?: boolean
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, skipAuth = false, headers: customHeaders, ...rest } = options
  const headers = new Headers(customHeaders)

  if (body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  if (!skipAuth) {
    const token = authStorage.getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }
  }

  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const response = await fetch(`${API_BASE_URL}${normalizedPath}`, {
    ...rest,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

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
    throw new ApiClientError(
      errBody?.message || `Request failed with status ${response.status}`,
      response.status,
      errBody?.code || `HTTP_${response.status}`,
      errBody?.details,
    )
  }

  return payload as T
}
