import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Activity, ArrowLeft, Play, ShieldCheck, ShieldOff } from 'lucide-react'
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useAuth } from '@/hooks/useAuth'
import {
  useConnectorConfigurationDetail,
  useConnectorHealthHistory,
  useConnectorRegistry,
  useConnectorSyncRuns,
  useTestConnectorConnection,
  useTriggerConnectorSync,
  useUpdateConnectorConfig,
} from '@/hooks/useConnectors'
import { formatTimestamp } from '@/lib/utils'
import { ConnectorLifecycleBadge } from '@/modules/connectors/LifecycleBadge'

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function ConnectorDetailModule() {
  const { id } = useParams<{ id: string }>()
  const { activeOrganization } = useAuth()
  const orgId = activeOrganization?.id
  const isUuid = Boolean(id && UUID_RE.test(id))

  const registryQuery = useConnectorRegistry(orgId)
  const cfgQuery = useConnectorConfigurationDetail(isUuid ? id : undefined, orgId)
  const healthQuery = useConnectorHealthHistory(isUuid ? id : undefined, orgId)
  const syncRunsQuery = useConnectorSyncRuns({
    organizationId: orgId,
    configurationId: isUuid ? id : undefined,
  })

  const testMutation = useTestConnectorConnection()
  const syncMutation = useTriggerConnectorSync()
  const updateMutation = useUpdateConnectorConfig()

  const [countryCode, setCountryCode] = useState('US')
  const [query, setQuery] = useState('')
  const [targetUrl, setTargetUrl] = useState('')
  const [forceRefresh, setForceRefresh] = useState(false)
  const [feedback, setFeedback] = useState<string | null>(null)
  const [errMsg, setErrMsg] = useState<string | null>(null)

  if (registryQuery.isLoading || (isUuid && cfgQuery.isLoading)) {
    return <LoadingState label="Loading connector telemetry and governance details..." />
  }

  const registryItem = (registryQuery.data ?? []).find(
    (r) =>
      r.connector_key === (cfgQuery.data?.connector_key || (!isUuid ? id : '')),
  )

  if (isUuid && cfgQuery.error) {
    return (
      <ErrorBanner
        title="Connector configuration unavailable"
        message={
          cfgQuery.error instanceof Error ? cfgQuery.error.message : 'Unable to load connector.'
        }
        onRetry={() => void cfgQuery.refetch()}
      />
    )
  }

  if (!isUuid && registryItem) {
    return (
      <div className="space-y-6">
        <Button type="button" variant="outline" size="sm" asChild>
          <Link to="/connectors">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Marketplace
          </Link>
        </Button>
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="text-lg">{registryItem.name}</CardTitle>
              <ConnectorLifecycleBadge state={registryItem.org_lifecycle_state} />
            </div>
            <CardDescription>{registryItem.permission_requirements}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs text-slate-300">
            <p>
              <span className="text-slate-400">Provider:</span> {registryItem.provider_name}
            </p>
            <p>
              <span className="text-slate-400">Supported Countries:</span>{' '}
              <span className="font-mono">{registryItem.supported_countries.join(', ')}</span>
            </p>
            <p>
              <span className="text-slate-400">Data Categories:</span>{' '}
              {registryItem.supported_data_categories.join(', ')}
            </p>
            <p>
              <span className="text-slate-400">Available Fields:</span>{' '}
              <span className="font-mono">
                {Array.isArray(registryItem.capabilities?.available_fields)
                  ? (registryItem.capabilities.available_fields as string[]).join(', ')
                  : 'Standard'}
              </span>
            </p>
            {registryItem.license_notes && (
              <p>
                <span className="text-slate-400">License & Terms:</span> {registryItem.license_notes}
              </p>
            )}
          </CardContent>
        </Card>
      </div>
    )
  }

  const cfg = cfgQuery.data
  if (!cfg) {
    return (
      <ErrorBanner
        title="Connector not found"
        message="The requested connector configuration or registry entry does not exist."
      />
    )
  }

  const healthHistory = healthQuery.data ?? []
  const syncRuns = syncRunsQuery.data ?? []

  return (
    <div className="min-w-0 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button type="button" variant="outline" size="sm" asChild>
          <Link to="/connectors">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Marketplace
          </Link>
        </Button>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={testMutation.isPending || !orgId}
            onClick={async () => {
              if (!orgId) return
              setErrMsg(null)
              setFeedback(null)
              try {
                const res = await testMutation.mutateAsync({
                  configurationId: cfg.id,
                  organizationId: orgId,
                })
                setFeedback(`Health check (${res.status}): ${res.message}`)
              } catch (e) {
                setErrMsg(e instanceof Error ? e.message : 'Health test failed.')
              }
            }}
          >
            <Activity className="h-3.5 w-3.5" aria-hidden="true" />
            Test Connection
          </Button>

          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={updateMutation.isPending || !orgId}
            onClick={async () => {
              if (!orgId) return
              await updateMutation.mutateAsync({
                configurationId: cfg.id,
                payload: {
                  organizationId: orgId,
                  policy: {
                    permission_granted: !(cfg.policy?.permission_granted ?? false),
                    allowed_domains: cfg.policy?.allowed_domains ?? cfg.allowed_domains,
                  },
                },
              })
            }}
          >
            {cfg.policy?.permission_granted ? (
              <>
                <ShieldOff className="h-3.5 w-3.5" aria-hidden="true" />
                Revoke Permission
              </>
            ) : (
              <>
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                Grant Source Policy Permission
              </>
            )}
          </Button>
        </div>
      </div>

      {feedback && (
        <div
          role="status"
          className="rounded-md border border-blue-500/40 bg-blue-950/30 px-4 py-2.5 text-xs text-blue-200"
        >
          {feedback}
        </div>
      )}
      {errMsg && (
        <div
          role="alert"
          className="rounded-md border border-red-500/40 bg-red-950/30 px-4 py-2.5 text-xs text-red-200"
        >
          {errMsg}
        </div>
      )}

      {/* Configuration & Capabilities Overview */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="text-base">{cfg.name}</CardTitle>
              <ConnectorLifecycleBadge state={cfg.lifecycle_state} />
            </div>
            <CardDescription className="font-mono text-xs">{cfg.connector_key}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5 text-xs text-slate-300">
            <p>
              <span className="text-slate-400">Encrypted Credentials:</span>{' '}
              {cfg.has_credentials ? cfg.credential_hint || 'Stored encrypted' : 'None stored'}
            </p>
            <p>
              <span className="text-slate-400">Source Policy Permission:</span>{' '}
              {cfg.policy?.permission_granted ? (
                <Badge variant="success">Granted</Badge>
              ) : (
                <Badge variant="warning">PERMISSION_REQUIRED</Badge>
              )}
            </p>
            <p>
              <span className="text-slate-400">Allowed Domains:</span>{' '}
              <span className="font-mono">
                {cfg.allowed_domains.length > 0 ? cfg.allowed_domains.join(', ') : 'Policy default'}
              </span>
            </p>
            <p>
              <span className="text-slate-400">Freshness Window:</span>{' '}
              <span className="font-mono">{cfg.freshness_window_hours}h</span>
            </p>
            <p>
              <span className="text-slate-400">Last Verified / Synced:</span>{' '}
              <span className="font-mono">
                {cfg.last_tested_at ? formatTimestamp(cfg.last_tested_at) : 'Never tested'} ·{' '}
                {cfg.last_synced_at ? formatTimestamp(cfg.last_synced_at) : 'Never synced'}
              </span>
            </p>
            {cfg.last_error && (
              <p className="text-red-400">
                <span className="font-semibold">Last Error:</span> {cfg.last_error}
              </p>
            )}
          </CardContent>
        </Card>

        {/* Manual Synchronize Form */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Run Governed Synchronization</CardTitle>
            <CardDescription>
              Executes through Source Governance, SSRF checks, rate limits, and immutable evidence
              storage.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label>Market Country</Label>
                <Select value={countryCode} onValueChange={setCountryCode}>
                  <SelectTrigger aria-label="Select sync country">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {(registryItem?.supported_countries ?? ['IN', 'US', 'GB', 'DE']).map((cc) => (
                      <SelectItem key={cc} value={cc}>
                        {cc}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="sync-query">Search Query / Barcode (Optional)</Label>
                <Input
                  id="sync-query"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="e.g., 3017620422003"
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="sync-url">Target URL Override (Optional)</Label>
              <Input
                id="sync-url"
                value={targetUrl}
                onChange={(e) => setTargetUrl(e.target.value)}
                placeholder={String(cfg.config_settings?.target_url || 'https://...')}
              />
            </div>
            <div className="flex items-center justify-between pt-1">
              <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={forceRefresh}
                  onChange={(e) => setForceRefresh(e.target.checked)}
                />
                Bypass freshness window (`force_refresh`)
              </label>
              <Button
                type="button"
                disabled={syncMutation.isPending || !orgId}
                onClick={async () => {
                  if (!orgId) return
                  setErrMsg(null)
                  setFeedback(null)
                  try {
                    const run = await syncMutation.mutateAsync({
                      configurationId: cfg.id,
                      organizationId: orgId,
                      countryCode,
                      query: query.trim() || undefined,
                      targetUrl: targetUrl.trim() || undefined,
                      forceRefresh,
                    })
                    setFeedback(
                      `Sync ${run.status}: ${run.items_normalized} products, ${run.prices_recorded} prices, ${run.reviews_recorded} reviews.`,
                    )
                  } catch (e) {
                    setErrMsg(e instanceof Error ? e.message : 'Sync blocked or failed.')
                  }
                }}
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                {syncMutation.isPending ? 'Syncing...' : 'Run Sync Now'}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Sync Run History */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Synchronization History ({syncRuns.length})</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Timestamp</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Products</TableHead>
                <TableHead>Prices</TableHead>
                <TableHead>Reviews</TableHead>
                <TableHead>Errors / Notes</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {syncRuns.map((run) => (
                <TableRow key={run.id}>
                  <TableCell className="font-mono text-xs text-slate-300">
                    {formatTimestamp(run.created_at)}
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant={
                        run.status === 'completed'
                          ? 'success'
                          : run.status === 'failed'
                            ? 'danger'
                            : 'default'
                      }
                    >
                      {run.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono text-xs">{run.items_normalized}</TableCell>
                  <TableCell className="font-mono text-xs">{run.prices_recorded}</TableCell>
                  <TableCell className="font-mono text-xs">{run.reviews_recorded}</TableCell>
                  <TableCell className="max-w-xs truncate text-xs text-slate-400">
                    {run.freshness_skipped
                      ? 'Skipped within freshness SLA'
                      : run.error_summary || 'Clean execution'}
                  </TableCell>
                </TableRow>
              ))}
              {syncRuns.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-center text-xs text-slate-400">
                    No synchronization runs recorded yet.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Health Check Log */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Health Verification History ({healthHistory.length})</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Checked At</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Latency</TableHead>
                <TableHead>HTTP</TableHead>
                <TableHead>Message</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {healthHistory.map((h) => (
                <TableRow key={h.id}>
                  <TableCell className="font-mono text-xs">{formatTimestamp(h.checked_at)}</TableCell>
                  <TableCell>
                    <Badge variant={h.healthy ? 'success' : 'danger'}>{h.status}</Badge>
                  </TableCell>
                  <TableCell className="font-mono text-xs">
                    {h.latency_ms !== null ? `${h.latency_ms} ms` : '—'}
                  </TableCell>
                  <TableCell className="font-mono text-xs">{h.http_status ?? '—'}</TableCell>
                  <TableCell className="text-xs text-slate-300">{h.message}</TableCell>
                </TableRow>
              ))}
              {healthHistory.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-center text-xs text-slate-400">
                    No health checks recorded yet. Click Test Connection to verify this provider.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
