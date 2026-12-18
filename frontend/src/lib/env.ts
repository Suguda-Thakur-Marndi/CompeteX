const DEFAULT_DEV_API_BASE = 'http://localhost:8000/api/v1'
const DEFAULT_PROD_API_BASE = '/api/v1'

export interface EnvValidationResult {
  apiBaseUrl: string
  warnings: string[]
  isValid: boolean
}

export function validateFrontendEnv(rawApiBase?: string): EnvValidationResult {
  const warnings: string[] = []
  const trimmed = (rawApiBase ?? '').trim().replace(/\/+$/, '')

  if (!trimmed) {
    const fallback = import.meta.env.PROD ? DEFAULT_PROD_API_BASE : DEFAULT_DEV_API_BASE
    if (import.meta.env.PROD) {
      warnings.push('VITE_API_BASE_URL is unset; defaulting to same-origin /api/v1 proxy path.')
    }
    return { apiBaseUrl: fallback, warnings, isValid: true }
  }

  const isRelative = trimmed.startsWith('/')
  const isHttp = trimmed.startsWith('http://') || trimmed.startsWith('https://')
  if (!isRelative && !isHttp) {
    warnings.push(
      `VITE_API_BASE_URL ("${trimmed}") must start with /, http://, or https://. Falling back safely.`,
    )
    return {
      apiBaseUrl: import.meta.env.PROD ? DEFAULT_PROD_API_BASE : DEFAULT_DEV_API_BASE,
      warnings,
      isValid: false,
    }
  }

  if (import.meta.env.PROD && trimmed.startsWith('http://localhost')) {
    warnings.push('Production build points to http://localhost; verify reverse-proxy configuration.')
  }

  return { apiBaseUrl: trimmed, warnings, isValid: true }
}

export function getApiBaseUrl(): string {
  return validateFrontendEnv(import.meta.env.VITE_API_BASE_URL).apiBaseUrl
}
