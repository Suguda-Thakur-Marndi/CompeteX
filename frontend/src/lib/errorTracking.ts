/**
 * Lightweight, secret-scrubbed frontend error tracking configuration.
 * Safe no-op when VITE_SENTRY_DSN is unset so local development never breaks.
 * Never invent DSNs — supply a real Sentry DSN strictly via deployment environment variables.
 */

export interface FrontendErrorTrackingStatus {
  configured: boolean
  valid: boolean
  environment: string
  release: string
  reason?: string
}

export interface ScrubbedFrontendError {
  message: string
  name: string
  scope: string
  environment: string
  release: string
  timestamp: string
}

const SECRET_PATTERNS: RegExp[] = [
  /Bearer\s+[A-Za-z0-9\-._~+/]+=*/gi,
  /AIza[0-9A-Za-z\-_]{20,}/g,
  /sk-[A-Za-z0-9\-_]{16,}/g,
  /AKIA[0-9A-Z]{16}/g,
  /(password|secret|token|api_key|apikey|csrf)=[^&\s]+/gi,
  /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g,
]

let cachedStatus: FrontendErrorTrackingStatus = {
  configured: false,
  valid: false,
  environment: 'development',
  release: 'competex-frontend@0.1.0',
  reason: 'Not initialized',
}

export function validateSentryDsn(rawDsn?: string): { valid: boolean; reason?: string } {
  const trimmed = (rawDsn ?? '').trim()
  if (!trimmed) {
    return { valid: false, reason: 'VITE_SENTRY_DSN not set' }
  }
  try {
    const parsed = new URL(trimmed)
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
      return { valid: false, reason: 'DSN must use https:// or http://' }
    }
    if (!parsed.username || !parsed.hostname || !parsed.pathname || parsed.pathname === '/') {
      return { valid: false, reason: 'DSN missing public key, host, or project id' }
    }
    return { valid: true }
  } catch {
    return { valid: false, reason: 'Malformed DSN URL' }
  }
}

export function scrubErrorText(raw: string): string {
  let clean = raw
  for (const pattern of SECRET_PATTERNS) {
    clean = clean.replace(pattern, '***REDACTED***')
  }
  return clean.slice(0, 1000)
}

export function initFrontendErrorTracking(env?: {
  dsn?: string
  environment?: string
  release?: string
}): FrontendErrorTrackingStatus {
  const rawDsn = env?.dsn ?? (import.meta.env.VITE_SENTRY_DSN as string | undefined)
  const environment =
    env?.environment ??
    (import.meta.env.VITE_APP_ENVIRONMENT as string | undefined) ??
    (import.meta.env.PROD ? 'production' : 'development')
  const release =
    env?.release ??
    (import.meta.env.VITE_APP_RELEASE as string | undefined) ??
    'competex-frontend@0.1.0'

  const check = validateSentryDsn(rawDsn)
  cachedStatus = {
    configured: Boolean(rawDsn && rawDsn.trim()),
    valid: check.valid,
    environment,
    release,
    reason: check.valid
      ? 'Configured (install @sentry/react or configure ingest transport for live delivery)'
      : check.reason,
  }
  return cachedStatus
}

export function getFrontendErrorTrackingStatus(): FrontendErrorTrackingStatus {
  return cachedStatus
}

export function buildScrubbedErrorPayload(
  error: Error,
  scope = 'app',
): ScrubbedFrontendError {
  return {
    name: scrubErrorText(error.name || 'Error'),
    message: scrubErrorText(error.message || 'Unexpected client error'),
    scope: scrubErrorText(scope),
    environment: cachedStatus.environment,
    release: cachedStatus.release,
    timestamp: new Date().toISOString(),
  }
}

export function reportFrontendError(error: Error, scope = 'app'): ScrubbedFrontendError {
  const payload = buildScrubbedErrorPayload(error, scope)
  if (import.meta.env.DEV) {
    console.error(`[ErrorTracking:${payload.scope}]`, payload)
  }
  return payload
}
