import { useState } from 'react'
import type { FormEvent } from 'react'
import { Bell, CheckCheck, Mail, Save } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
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
import {
  useNotificationActions,
  useNotificationPreferences,
  useNotifications,
} from '@/hooks/useMonitoring'
import { formatTimestamp } from '@/lib/utils'
import type { AlertSeverity } from '@/types/monitoring'

export function NotificationSettingsModule() {
  const { activeOrganization } = useAuth()
  const prefsQuery = useNotificationPreferences(activeOrganization?.id)
  const notifsQuery = useNotifications({ organizationId: activeOrganization?.id, limit: 50 })
  const actions = useNotificationActions()

  const [draft, setDraft] = useState<{
    inAppEnabled?: boolean
    emailEnabled?: boolean
    minSeverity?: AlertSeverity
    quietStart?: string
    quietEnd?: string
    timezone?: string
    digestEnabled?: boolean
    immediateHigh?: boolean
    emailOverride?: string
  }>({})
  const [savedBanner, setSavedBanner] = useState(false)

  if (prefsQuery.isLoading || notifsQuery.isLoading) {
    return <LoadingState label="Loading notification settings and delivery inbox..." />
  }

  if (prefsQuery.isError) {
    return (
      <ErrorBanner
        message={prefsQuery.error?.message || 'Unable to load notification preferences'}
        onRetry={() => void prefsQuery.refetch()}
      />
    )
  }

  const prefs = prefsQuery.data && !Array.isArray(prefsQuery.data) ? prefsQuery.data : null
  const notifications = Array.isArray(notifsQuery.data?.notifications)
    ? notifsQuery.data.notifications
    : []
  const unreadCount = notifsQuery.data?.unread_count ?? 0
  const smtpConfigured = Boolean(prefs?.email_provider_configured)

  const inAppEnabled = draft.inAppEnabled ?? prefs?.in_app_enabled ?? true
  const emailEnabled = draft.emailEnabled ?? prefs?.email_enabled ?? false
  const minSeverity = draft.minSeverity ?? ((prefs?.min_severity as AlertSeverity) || 'low')
  const quietStart = draft.quietStart ?? prefs?.quiet_hours_start ?? ''
  const quietEnd = draft.quietEnd ?? prefs?.quiet_hours_end ?? ''
  const timezone = draft.timezone ?? prefs?.timezone ?? 'UTC'
  const digestEnabled = draft.digestEnabled ?? prefs?.daily_digest_enabled ?? false
  const immediateHigh = draft.immediateHigh ?? prefs?.immediate_high_priority ?? true
  const emailOverride = draft.emailOverride ?? prefs?.email_address_override ?? ''

  const handleSave = (e: FormEvent) => {
    e.preventDefault()
    if (!activeOrganization) return
    setSavedBanner(false)
    actions.updatePrefs.mutate(
      {
        organization_id: activeOrganization.id,
        in_app_enabled: inAppEnabled,
        email_enabled: emailEnabled,
        min_severity: minSeverity,
        quiet_hours_start: quietStart.trim() || null,
        quiet_hours_end: quietEnd.trim() || null,
        timezone: timezone.trim() || 'UTC',
        daily_digest_enabled: digestEnabled,
        immediate_high_priority: immediateHigh,
        email_address_override: emailOverride.trim() || null,
      },
      {
        onSuccess: () => {
          setDraft({})
          setSavedBanner(true)
        },
      },
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-blue-400" aria-hidden="true" />
              <CardTitle>In-App Notification Channel</CardTitle>
            </div>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs">
            <span className="text-slate-300">Workspace Delivery & Inbox Tracking</span>
            <Badge variant={inAppEnabled ? 'success' : 'muted'}>
              {inAppEnabled ? 'Enabled' : 'Disabled'}
            </Badge>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Mail className="h-4 w-4 text-blue-400" aria-hidden="true" />
              <CardTitle>Email Notification Channel</CardTitle>
            </div>
          </CardHeader>
          <CardContent className="space-y-1 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-slate-300">Provider: {prefs?.email_provider_name ?? 'unconfigured'}</span>
              <Badge variant={smtpConfigured ? 'success' : 'warning'}>
                {smtpConfigured ? 'Configured' : 'Unavailable'}
              </Badge>
            </div>
            {!smtpConfigured && (
              <p className="text-[11px] text-amber-200/80">
                SMTP credentials are not configured; email deliveries log cleanly as unavailable without faking delivery.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Alert Routing Preferences & Quiet Hours</CardTitle>
          <CardDescription>
            Control severity filters, IANA timezone quiet hours, and daily digest batching
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label>Minimum Severity</Label>
              <Select
                value={minSeverity}
                onValueChange={(v) => setDraft((d) => ({ ...d, minSeverity: v as AlertSeverity }))}
              >
                <SelectTrigger aria-label="Minimum notification severity">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="informational">Informational</SelectItem>
                  <SelectItem value="low">Low</SelectItem>
                  <SelectItem value="medium">Medium</SelectItem>
                  <SelectItem value="high">High</SelectItem>
                  <SelectItem value="critical">Critical</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="notif-tz">Timezone (IANA)</Label>
              <Input
                id="notif-tz"
                value={timezone}
                onChange={(e) => setDraft((d) => ({ ...d, timezone: e.target.value }))}
                placeholder="UTC, America/New_York, Europe/Berlin, Asia/Kolkata"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="quiet-start">Quiet Hours Start (HH:MM)</Label>
              <Input
                id="quiet-start"
                value={quietStart}
                onChange={(e) => setDraft((d) => ({ ...d, quietStart: e.target.value }))}
                placeholder="22:00"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="quiet-end">Quiet Hours End (HH:MM)</Label>
              <Input
                id="quiet-end"
                value={quietEnd}
                onChange={(e) => setDraft((d) => ({ ...d, quietEnd: e.target.value }))}
                placeholder="07:00"
              />
            </div>

            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="email-override">Notification Email Override (optional)</Label>
              <Input
                id="email-override"
                type="email"
                value={emailOverride}
                onChange={(e) => setDraft((d) => ({ ...d, emailOverride: e.target.value }))}
                placeholder="Defaults to account email if omitted"
              />
            </div>

            <div className="flex flex-wrap gap-5 sm:col-span-2 text-xs text-slate-200">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={inAppEnabled}
                  onChange={(e) => setDraft((d) => ({ ...d, inAppEnabled: e.target.checked }))}
                  className="accent-blue-500"
                />
                In-App Notifications
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={emailEnabled}
                  onChange={(e) => setDraft((d) => ({ ...d, emailEnabled: e.target.checked }))}
                  className="accent-blue-500"
                />
                Email Alerts
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={digestEnabled}
                  onChange={(e) => setDraft((d) => ({ ...d, digestEnabled: e.target.checked }))}
                  className="accent-blue-500"
                />
                Daily Notification Digest
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={immediateHigh}
                  onChange={(e) => setDraft((d) => ({ ...d, immediateHigh: e.target.checked }))}
                  className="accent-blue-500"
                />
                Immediate High / Critical Bypass
              </label>
            </div>

            {actions.updatePrefs.isError && (
              <div className="sm:col-span-2">
                <ErrorBanner message={actions.updatePrefs.error.message} />
              </div>
            )}

            {savedBanner && (
              <p className="text-xs text-emerald-300 sm:col-span-2">
                Notification preferences saved.
              </p>
            )}

            <div className="sm:col-span-2 flex justify-end">
              <Button type="submit" disabled={actions.updatePrefs.isPending}>
                <Save className="h-3.5 w-3.5" aria-hidden="true" />
                Save Preferences
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>Notification Inbox & Delivery Ledger</CardTitle>
            <CardDescription>{unreadCount} unread notification(s)</CardDescription>
          </div>
          {unreadCount > 0 && activeOrganization && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => actions.markAllRead.mutate(activeOrganization.id)}
            >
              <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Mark All Read
            </Button>
          )}
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {notifications.length === 0 ? (
            <EmptyState
              icon={Bell}
              title="No notifications delivered yet"
              description="Triggered monitoring alerts will appear in your delivery inbox with channel and retry status."
            />
          ) : (
            notifications.map((n) => (
              <div
                key={n.id}
                className="flex flex-col gap-2 rounded-md border border-border bg-[#0d1524] p-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={n.is_read ? 'muted' : 'default'}>
                      {n.is_read ? 'Read' : 'Unread'}
                    </Badge>
                    <Badge variant="muted">{n.channel}</Badge>
                    <Badge
                      variant={
                        n.delivery_status === 'delivered'
                          ? 'success'
                          : n.delivery_status === 'failed'
                            ? 'danger'
                            : 'warning'
                      }
                    >
                      {n.delivery_status}
                    </Badge>
                    <span className="font-medium text-slate-100">{n.title}</span>
                  </div>
                  <p className="text-slate-300">{n.message}</p>
                  {n.last_error && <p className="text-[11px] text-amber-300">{n.last_error}</p>}
                  <p className="font-mono text-[10px] text-slate-500">
                    {formatTimestamp(n.created_at)}
                  </p>
                </div>
                {!n.is_read && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => actions.markRead.mutate(n.id)}
                  >
                    Mark Read
                  </Button>
                )}
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  )
}
