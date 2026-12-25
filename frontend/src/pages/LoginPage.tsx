import { useState } from 'react'
import type { FormEvent } from 'react'
import { ShieldCheck } from 'lucide-react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { ErrorBanner } from '@/components/StatePanels'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/hooks/useAuth'
import { AuthLayout } from '@/layouts/AuthLayout'
import { authService, type SSOProviderLookup } from '@/services/authService'

export function LoginPage() {
  const { isAuthenticated, login, sessionExpiredReason, clearSessionExpiredReason } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const redirectTo = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || '/'

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [ssoInfo, setSsoInfo] = useState<SSOProviderLookup | null>(null)
  const [ssoChecking, setSsoChecking] = useState(false)

  if (isAuthenticated) {
    return <Navigate to={redirectTo} replace />
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    clearSessionExpiredReason?.()
    setIsSubmitting(true)
    try {
      await login({ email, password })
      navigate(redirectTo, { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in')
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleCheckSso = async () => {
    if (!email.includes('@')) return
    setError(null)
    setSsoChecking(true)
    try {
      const info = await authService.lookupSso(email)
      setSsoInfo(info)
      if (!info.sso_available) {
        setError('No Enterprise SSO provider is configured for this email domain.')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to check SSO provider')
    } finally {
      setSsoChecking(false)
    }
  }

  const handleLaunchSso = async () => {
    if (!ssoInfo?.organization_slug) return
    setError(null)
    try {
      const init = await authService.initiateSso(ssoInfo.organization_slug, redirectTo)
      if (init.authorization_url.startsWith('https://') || init.authorization_url.startsWith('http://')) {
        window.location.assign(init.authorization_url)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to initiate SSO login')
    }
  }

  return (
    <AuthLayout
      title="Sign in to CompeteX AI"
      subtitle="Access your organization's global competitor intelligence workspace."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {sessionExpiredReason && !error && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-md border border-amber-500/40 bg-amber-950/30 px-3 py-2 text-xs text-amber-200"
          >
            {sessionExpiredReason}
          </div>
        )}
        {error && <ErrorBanner title="Authentication failed" message={error} />}
        <div className="space-y-1.5">
          <Label htmlFor="login-email">Work Email</Label>
          <Input
            id="login-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => {
              setEmail(e.target.value)
              setSsoInfo(null)
            }}
            placeholder="analyst@company.com"
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="login-password">Password</Label>
          <Input
            id="login-password"
            type="password"
            autoComplete="current-password"
            required={!ssoInfo?.sso_enforced}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••••••"
          />
        </div>
        <Button type="submit" className="w-full" disabled={isSubmitting}>
          {isSubmitting ? 'Signing in...' : 'Sign In'}
        </Button>

        <div className="relative py-1 text-center">
          <span className="text-[11px] uppercase tracking-wider text-slate-500">or</span>
        </div>

        {ssoInfo?.sso_available ? (
          <Button
            type="button"
            variant="outline"
            className="w-full border-blue-500/40 text-blue-200 hover:bg-blue-500/10"
            onClick={() => void handleLaunchSso()}
          >
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            Continue with {ssoInfo.display_name || 'Enterprise SSO'}
          </Button>
        ) : (
          <Button
            type="button"
            variant="outline"
            className="w-full"
            disabled={ssoChecking || !email.includes('@')}
            onClick={() => void handleCheckSso()}
          >
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            {ssoChecking ? 'Checking SSO...' : 'Sign in with Enterprise SSO'}
          </Button>
        )}
      </form>
      <p className="mt-5 text-center text-xs text-slate-400">
        Need a workspace?{' '}
        <Link to="/register" className="font-medium text-blue-400 hover:text-blue-300">
          Create an account
        </Link>
      </p>
    </AuthLayout>
  )
}
