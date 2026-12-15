import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  Clock,
  Pause,
  Play,
  Plus,
  Radio,
  RefreshCw,
  Trash2,
} from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { StatCard } from '@/components/StatCard'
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
import { useSources } from '@/hooks/useCollections'
import { useMarkets } from '@/hooks/useMarkets'
import {
  useCreateMonitoringConfig,
  useDetectedChanges,
  useMonitoringActions,
  useMonitoringConfigs,
} from '@/hooks/useMonitoring'
import { formatTimestamp } from '@/lib/utils'
import type { MonitoringFrequency, MonitoringTargetType } from '@/types/monitoring'

export function MonitoringCenterModule() {
  const { activeOrganization } = useAuth()
  const configsQuery = useMonitoringConfigs(activeOrganization?.id)
  const changesQuery = useDetectedChanges({ organizationId: activeOrganization?.id, limit: 10 })
  const marketsQuery = useMarkets()
  const sourcesQuery = useSources()
  const createConfig = useCreateMonitoringConfig()
  const actions = useMonitoringActions()

  const [name, setName] = useState('')
  const [targetType, setTargetType] = useState<MonitoringTargetType>('product')
  const [identifiersText, setIdentifiersText] = useState('')
  const [marketId, setMarketId] = useState<string>('none')
  const [frequency, setFrequency] = useState<MonitoringFrequency>('daily')
  const [selectedSources, setSelectedSources] = useState<string[]>([])
  const [autoResearch, setAutoResearch] = useState(false)
  const [showForm, setShowForm] = useState(false)

  if (configsQuery.isLoading) {
    return <LoadingState label="Loading continuous monitoring configurations..." />
  }

  if (configsQuery.isError) {
    return (
      <ErrorBanner
        message={configsQuery.error?.message || 'Failed to load monitoring configurations'}
        onRetry={() => void configsQuery.refetch()}
      />
    )
  }

  const configs = Array.isArray(configsQuery.data) ? configsQuery.data : []
  const recentChanges = Array.isArray(changesQuery.data?.changes) ? changesQuery.data.changes : []
  const markets = marketsQuery.data ?? []
  const sources = sourcesQuery.data ?? []
  const canMutate = activeOrganization ? activeOrganization.role !== 'viewer' : false

  const activeCount = configs.filter((c) => c.enabled && c.status === 'active').length
  const pausedCount = configs.filter((c) => !c.enabled || c.status === 'paused').length
  const nextDue = configs
    .map((c) => c.next_run_at)
    .filter((v): v is string => Boolean(v))
    .sort()[0]

  const toggleSource = (key: string) => {
    setSelectedSources((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key],
    )
  }

  const handleCreate = (e: FormEvent) => {
    e.preventDefault()
    if (!activeOrganization || !name.trim()) return
    const targetIdentifiers = identifiersText
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    createConfig.mutate(
      {
        organization_id: activeOrganization.id,
        market_id: marketId === 'none' ? null : marketId,
        name: name.trim(),
        target_type: targetType,
        target_identifiers: targetIdentifiers,
        selected_sources: selectedSources,
        frequency,
        enabled: true,
        auto_research_enabled: autoResearch,
      },
      {
        onSuccess: () => {
          setName('')
          setIdentifiersText('')
          setSelectedSources([])
          setAutoResearch(false)
          setShowForm(false)
        },
      },
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Active Monitors"
          value={activeCount}
          hint={`${pausedCount} paused schedule(s)`}
          icon={Radio}
        />
        <StatCard
          label="Next Scheduled Run"
          value={nextDue ? formatTimestamp(nextDue) : 'Manual Only'}
          hint="Enforced >= 60m minimum interval"
          icon={Clock}
        />
        <StatCard
          label="Recent Changes"
          value={recentChanges.length}
          hint="Verified observation transitions"
          icon={Activity}
        />
        <StatCard
          label="Active Connectors"
          value={sources.filter((s) => s.is_active).length}
          hint="Authorized acquisition sources"
          icon={RefreshCw}
        />
      </div>

      {canMutate && (
        <div className="flex items-center justify-between gap-3">
          <p className="text-xs text-slate-400">
            Configure bounded continuous monitors across products, competitors, matches, and markets.
          </p>
          <Button type="button" size="sm" onClick={() => setShowForm((prev) => !prev)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {showForm ? 'Close Form' : 'New Monitor'}
          </Button>
        </div>
      )}

      {showForm && canMutate && (
        <Card>
          <CardHeader>
            <CardTitle>Create Monitoring Configuration</CardTitle>
            <CardDescription>
              Uses existing authorized sources and enforces atomic locking cleanly.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreate} className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="monitor-name">Monitor Name</Label>
                <Input
                  id="monitor-name"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Daily Wireless Headphones Monitor"
                />
              </div>

              <div className="space-y-1.5">
                <Label>Target Scope</Label>
                <Select
                  value={targetType}
                  onValueChange={(v) => setTargetType(v as MonitoringTargetType)}
                >
                  <SelectTrigger aria-label="Monitoring target type">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="product">Selected Products</SelectItem>
                    <SelectItem value="competitor">Selected Competitors</SelectItem>
                    <SelectItem value="product_match">Validated Product Matches</SelectItem>
                    <SelectItem value="market">Market Scope</SelectItem>
                    <SelectItem value="source_catalog">Permitted Feed / Catalog</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label>Frequency</Label>
                <Select
                  value={frequency}
                  onValueChange={(v) => setFrequency(v as MonitoringFrequency)}
                >
                  <SelectTrigger aria-label="Monitoring frequency">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="hourly">Every 1 hour</SelectItem>
                    <SelectItem value="every_6h">Every 6 hours</SelectItem>
                    <SelectItem value="every_12h">Every 12 hours</SelectItem>
                    <SelectItem value="daily">Daily</SelectItem>
                    <SelectItem value="weekly">Weekly</SelectItem>
                    <SelectItem value="manual">Manual only</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label>Target Market</Label>
                <Select value={marketId} onValueChange={setMarketId}>
                  <SelectTrigger aria-label="Monitoring market">
                    <SelectValue placeholder="All markets" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">All Markets</SelectItem>
                    {markets.map((m) => (
                      <SelectItem key={m.id} value={m.id}>
                        {m.code} — {m.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5 sm:col-span-2">
                <Label htmlFor="monitor-targets">
                  Target Identifiers or Permitted Feed URLs (comma-separated, optional)
                </Label>
                <Input
                  id="monitor-targets"
                  value={identifiersText}
                  onChange={(e) => setIdentifiersText(e.target.value)}
                  placeholder="Product UUIDs or https://merchant.example/feed.xml"
                />
              </div>

              <div className="space-y-2 sm:col-span-2">
                <Label>Authorized Sources</Label>
                <div className="flex flex-wrap gap-3">
                  {sources.map((src) => (
                    <label
                      key={src.id}
                      className="flex cursor-pointer items-center gap-2 rounded-md border border-border bg-[#0d1524] px-3 py-1.5 text-xs text-slate-200"
                    >
                      <input
                        type="checkbox"
                        checked={selectedSources.includes(src.source_key)}
                        onChange={() => toggleSource(src.source_key)}
                        className="accent-blue-500"
                      />
                      <span>{src.source_key}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div className="flex items-center gap-2 sm:col-span-2">
                <input
                  id="auto-research-chk"
                  type="checkbox"
                  checked={autoResearch}
                  onChange={(e) => setAutoResearch(e.target.checked)}
                  className="accent-blue-500"
                />
                <Label htmlFor="auto-research-chk" className="text-xs text-slate-300">
                  Enable bounded automated follow-up research on High/Critical alerts
                </Label>
              </div>

              {createConfig.isError && (
                <div className="sm:col-span-2">
                  <ErrorBanner message={createConfig.error.message} />
                </div>
              )}

              <div className="sm:col-span-2 flex justify-end">
                <Button type="submit" disabled={createConfig.isPending}>
                  {createConfig.isPending ? 'Creating...' : 'Save Monitoring Config'}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Monitoring Schedules & Health</CardTitle>
          <CardDescription>
            Live status, next execution timestamps, last successful runs, and lock coordination
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {configs.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={Radio}
                badge="Phase 5 · Monitoring"
                title="No monitoring schedules configured yet"
                description="Create a monitoring configuration to continuously check product pricing, availability, catalogs, and data quality."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Monitor</TableHead>
                  <TableHead>Scope / Frequency</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Next Scheduled</TableHead>
                  <TableHead>Last Success</TableHead>
                  <TableHead className="text-right">Controls</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {configs.map((cfg) => (
                  <TableRow key={cfg.id}>
                    <TableCell>
                      <Link
                        to={`/monitoring/${cfg.id}`}
                        className="font-medium text-blue-300 hover:underline"
                      >
                        {cfg.name}
                      </Link>
                      {cfg.last_error_summary && (
                        <p className="mt-0.5 text-[11px] text-amber-300">
                          {cfg.last_error_summary}
                        </p>
                      )}
                    </TableCell>
                    <TableCell className="text-xs text-slate-300">
                      <span className="font-mono">{cfg.target_type}</span> · {cfg.frequency}
                    </TableCell>
                    <TableCell>
                      <Badge variant={cfg.enabled ? 'success' : 'muted'}>
                        {cfg.is_locked ? 'running' : cfg.status}
                      </Badge>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {cfg.next_run_at ? formatTimestamp(cfg.next_run_at) : 'Manual'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400">
                      {cfg.last_success_at ? formatTimestamp(cfg.last_success_at) : '—'}
                    </TableCell>
                    <TableCell className="text-right">
                      {canMutate && (
                        <div className="flex justify-end gap-1.5">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={actions.runNow.isPending}
                            onClick={() => actions.runNow.mutate(cfg.id)}
                          >
                            Run
                          </Button>
                          {cfg.enabled ? (
                            <Button
                              type="button"
                              variant="outline"
                              size="icon"
                              aria-label={`Pause ${cfg.name}`}
                              onClick={() => actions.pause.mutate(cfg.id)}
                            >
                              <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                            </Button>
                          ) : (
                            <Button
                              type="button"
                              variant="outline"
                              size="icon"
                              aria-label={`Resume ${cfg.name}`}
                              onClick={() => actions.resume.mutate(cfg.id)}
                            >
                              <Play className="h-3.5 w-3.5" aria-hidden="true" />
                            </Button>
                          )}
                          <Button
                            type="button"
                            variant="outline"
                            size="icon"
                            aria-label={`Delete ${cfg.name}`}
                            onClick={() => actions.remove.mutate(cfg.id)}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-red-400" aria-hidden="true" />
                          </Button>
                        </div>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {recentChanges.length > 0 && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle>Latest Detected Changes</CardTitle>
              <CardDescription>Audited deltas produced across active monitors</CardDescription>
            </div>
            <Button asChild variant="outline" size="sm">
              <Link to="/changes">View All Changes</Link>
            </Button>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {recentChanges.slice(0, 5).map((ch) => (
              <div
                key={ch.id}
                className="flex items-center justify-between rounded-md border border-border bg-[#0d1524] px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <Badge variant="muted">{ch.change_category}</Badge>
                    <Badge variant={ch.severity === 'critical' || ch.severity === 'high' ? 'danger' : 'warning'}>
                      {ch.severity}
                    </Badge>
                    <span className="truncate font-medium text-slate-200">{ch.summary}</span>
                  </div>
                </div>
                <span className="ml-3 shrink-0 font-mono text-[11px] text-slate-400">
                  {formatTimestamp(ch.detected_at)}
                </span>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
