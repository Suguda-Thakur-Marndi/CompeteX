import { useCallback, useEffect, useState } from 'react'
import { KeyRound, LogOut, RefreshCw, Shield, Trash2 } from 'lucide-react'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAuth } from '@/hooks/useAuth'
import { formatTimestamp } from '@/lib/utils'
import { authService, type AuthSessionItem } from '@/services/authService'
import {
  enterpriseService,
  type AuditEventItem,
  type SecurityPolicy,
  type SSOConfig,
} from '@/services/enterpriseService'

export function ActiveSessionsPanel() {
  const { logoutAll } = useAuth()
  const [sessions, setSessions] = useState<AuthSessionItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      setSessions(await authService.listSessions())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load active sessions')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    authService
      .listSessions()
      .then((rows) => {
        if (!cancelled) {
          setSessions(rows)
          setError(null)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Unable to load active sessions')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const handleRevoke = async (id: string) => {
    try {
      await authService.revokeSession(id)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to revoke session')
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <CardTitle className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-blue-400" aria-hidden="true" />
            Active HttpOnly Sessions
          </CardTitle>
          <CardDescription>
            Browser sessions use HttpOnly Secure cookies with rotating refresh tokens and CSRF protection.
          </CardDescription>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => void load()}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
          {logoutAll && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="border-red-500/40 text-red-300 hover:bg-red-950/30"
              onClick={() => void logoutAll()}
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              Sign Out All Devices
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {error && <ErrorBanner message={error} onRetry={() => void load()} />}
        {loading ? (
          <LoadingState label="Loading active sessions..." />
        ) : sessions.length === 0 ? (
          <p className="text-xs text-slate-400">No active rotating sessions recorded.</p>
        ) : (
          <div className="space-y-2">
            {sessions.map((s) => (
              <div
                key={s.id}
                className="flex flex-col justify-between gap-2 rounded-md border border-border bg-[#0d1524] p-3 sm:flex-row sm:items-center"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs uppercase text-slate-200">{s.auth_method}</span>
                    {s.is_current && <Badge variant="success">Current</Badge>}
                  </div>
                  <p className="truncate text-[11px] text-slate-400">
                    {s.user_agent || 'Browser / API Client'}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    Started {formatTimestamp(s.created_at)} · Expires {formatTimestamp(s.expires_at)}
                  </p>
                </div>
                {!s.is_current && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => void handleRevoke(s.id)}
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Revoke
                  </Button>
                )}
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

export function EnterpriseSsoPanel({
  organizationId,
  canManage,
}: {
  organizationId: string
  canManage: boolean
}) {
  const [config, setConfig] = useState<SSOConfig | null>(null)
  const [displayName, setDisplayName] = useState('Enterprise SSO')
  const [providerType, setProviderType] = useState<'oidc' | 'oauth2' | 'saml'>('oidc')
  const [providerPreset, setProviderPreset] = useState<'entra_id' | 'google_workspace' | 'okta' | 'custom'>('entra_id')
  const [discoveryUrl, setDiscoveryUrl] = useState('')
  const [clientId, setClientId] = useState('')
  const [clientSecret, setClientSecret] = useState('')
  const [domainsText, setDomainsText] = useState('')
  const [isEnabled, setIsEnabled] = useState(false)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!canManage) return
    let cancelled = false
    enterpriseService
      .getSsoConfig(organizationId)
      .then((cfg) => {
        if (cancelled) return
        setConfig(cfg)
        if (cfg) {
          setDisplayName(cfg.display_name)
          setProviderType(cfg.provider_type)
          setProviderPreset(cfg.provider_preset)
          setDiscoveryUrl(cfg.discovery_url ?? '')
          setClientId(cfg.client_id ?? '')
          setDomainsText(cfg.allowed_domains.join(', '))
          setIsEnabled(cfg.is_enabled)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Unable to load SSO config')
        }
      })
    return () => {
      cancelled = true
    }
  }, [organizationId, canManage])

  const handleSave = async () => {
    setError(null)
    setStatusMsg(null)
    try {
      const allowed_domains = domainsText
        .split(',')
        .map((d) => d.trim())
        .filter(Boolean)
      const saved = await enterpriseService.updateSsoConfig(organizationId, {
        display_name: displayName,
        provider_type: providerType,
        provider_preset: providerPreset,
        discovery_url: discoveryUrl || undefined,
        client_id: clientId || undefined,
        client_secret: clientSecret || undefined,
        allowed_domains,
        is_enabled: isEnabled,
      })
      setConfig(saved)
      setClientSecret('')
      setStatusMsg('Enterprise SSO configuration saved.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save SSO config')
    }
  }

  const handleDiscover = async () => {
    setError(null)
    setStatusMsg(null)
    try {
      const saved = await enterpriseService.discoverSso(organizationId)
      setConfig(saved)
      setStatusMsg('OIDC discovery metadata synchronized cleanly.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'OIDC discovery failed')
    }
  }

  if (!canManage) {
    return (
      <Card>
        <CardContent className="p-6 text-xs text-slate-400">
          Organization owner or admin privileges are required to view or edit Enterprise SSO settings.
        </CardContent>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Shield className="h-4 w-4 text-blue-400" aria-hidden="true" />
          Enterprise Single Sign-On (OIDC / OAuth 2.0 / SAML 2.0)
        </CardTitle>
        <CardDescription>
          Compatible with Microsoft Entra ID, Google Workspace, Okta, and custom SAML 2.0 providers.
          Client secrets are encrypted at rest and never exposed.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {error && <ErrorBanner message={error} />}
        {statusMsg && <p className="text-xs text-emerald-300">{statusMsg}</p>}
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="sso-display">Display Name</Label>
            <Input id="sso-display" value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label>Protocol</Label>
            <Select value={providerType} onValueChange={(v) => setProviderType(v as 'oidc' | 'oauth2' | 'saml')}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="oidc">OpenID Connect (OIDC)</SelectItem>
                <SelectItem value="oauth2">OAuth 2.0 (PKCE)</SelectItem>
                <SelectItem value="saml">SAML 2.0</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label>Provider Preset</Label>
            <Select value={providerPreset} onValueChange={(v) => setProviderPreset(v as 'entra_id' | 'google_workspace' | 'okta' | 'custom')}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="entra_id">Microsoft Entra ID</SelectItem>
                <SelectItem value="google_workspace">Google Workspace</SelectItem>
                <SelectItem value="okta">Okta</SelectItem>
                <SelectItem value="custom">Custom IdP</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="sso-domains">Allowed Domains (comma-separated)</Label>
            <Input
              id="sso-domains"
              placeholder="acme.com, subsidiary.acme.com"
              value={domainsText}
              onChange={(e) => setDomainsText(e.target.value)}
            />
          </div>
          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="sso-discovery">OIDC Discovery URL</Label>
            <Input
              id="sso-discovery"
              placeholder="https://login.microsoftonline.com/<tenant>/v2.0/.well-known/openid-configuration"
              value={discoveryUrl}
              onChange={(e) => setDiscoveryUrl(e.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="sso-client-id">Client ID</Label>
            <Input id="sso-client-id" value={clientId} onChange={(e) => setClientId(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="sso-secret">
              Client Secret {config?.secret_hint ? `(Saved: ${config.secret_hint})` : ''}
            </Label>
            <Input
              id="sso-secret"
              type="password"
              placeholder="Enter new secret to rotate"
              value={clientSecret}
              onChange={(e) => setClientSecret(e.target.value)}
            />
          </div>
        </div>
        <label className="flex items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={isEnabled}
            onChange={(e) => setIsEnabled(e.target.checked)}
          />
          Enable Enterprise SSO sign-in for allowed domains
        </label>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" onClick={() => void handleSave()}>
            Save SSO Configuration
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={() => void handleDiscover()}>
            Run OIDC Discovery
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}

export function GovernancePolicyAuditPanel({
  organizationId,
  canManage,
}: {
  organizationId: string
  canManage: boolean
}) {
  const [policy, setPolicy] = useState<SecurityPolicy | null>(null)
  const [events, setEvents] = useState<AuditEventItem[]>([])
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    enterpriseService
      .getSecurityPolicy(organizationId)
      .then((pol) => {
        if (!cancelled) setPolicy(pol)
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Unable to load governance policy')
        }
      })
    if (canManage) {
      enterpriseService
        .listAuditEvents(organizationId, 20, 0)
        .then((audit) => {
          if (!cancelled) setEvents(audit.items)
        })
        .catch(() => {
          // Non-fatal audit list fetch error
        })
    }
    return () => {
      cancelled = true
    }
  }, [organizationId, canManage])

  const savePolicy = async () => {
    if (!policy) return
    setError(null)
    setNotice(null)
    try {
      const updated = await enterpriseService.updateSecurityPolicy(organizationId, policy)
      setPolicy(updated)
      setNotice('Organization security policy saved and recorded in audit trail.')
      if (canManage) {
        const audit = await enterpriseService.listAuditEvents(organizationId, 20, 0)
        setEvents(audit.items)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update policy')
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Organization Security & Governance Policy</CardTitle>
          <CardDescription>
            Enforce SSO policies, session timeouts, separation of duties, and human-in-the-loop cost controls.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {error && <ErrorBanner message={error} />}
          {notice && <p className="text-xs text-emerald-300">{notice}</p>}
          {policy && (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    disabled={!canManage}
                    checked={policy.enforce_sso}
                    onChange={(e) => setPolicy({ ...policy, enforce_sso: e.target.checked })}
                  />
                  Enforce SSO for organization members
                </label>
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    disabled={!canManage}
                    checked={policy.allow_password_fallback}
                    onChange={(e) => setPolicy({ ...policy, allow_password_fallback: e.target.checked })}
                  />
                  Allow password fallback login
                </label>
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    disabled={!canManage}
                    checked={policy.require_mfa_claim}
                    onChange={(e) => setPolicy({ ...policy, require_mfa_claim: e.target.checked })}
                  />
                  Require IdP MFA claim (amr)
                </label>
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    disabled={!canManage}
                    checked={policy.require_separation_of_duties}
                    onChange={(e) =>
                      setPolicy({ ...policy, require_separation_of_duties: e.target.checked })
                    }
                  />
                  Enforce HITL separation of duties
                </label>
              </div>
              {canManage && (
                <Button type="button" size="sm" onClick={() => void savePolicy()}>
                  Save Security Policy
                </Button>
              )}
            </>
          )}
        </CardContent>
      </Card>

      {canManage && (
        <Card>
          <CardHeader>
            <CardTitle>Enterprise Audit Trail</CardTitle>
            <CardDescription>Immutable log of SSO, session, role, and policy mutations.</CardDescription>
          </CardHeader>
          <CardContent>
            {events.length === 0 ? (
              <p className="text-xs text-slate-400">No enterprise audit events recorded yet.</p>
            ) : (
              <div className="space-y-2">
                {events.map((ev) => (
                  <div
                    key={ev.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-[#0d1524] px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2">
                      <Badge variant={ev.outcome === 'success' ? 'success' : 'warning'}>
                        {ev.outcome}
                      </Badge>
                      <span className="font-mono text-slate-200">{ev.event_type}</span>
                    </div>
                    <span className="text-[11px] text-slate-500">
                      {formatTimestamp(ev.created_at)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
