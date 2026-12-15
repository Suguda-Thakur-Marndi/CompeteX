import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, BellRing, Check, CheckCircle2, Plus, Trash2 } from 'lucide-react'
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/hooks/useAuth'
import { useAlertActions, useAlertRules, useAlerts } from '@/hooks/useMonitoring'
import { formatTimestamp } from '@/lib/utils'
import type { ChangeCategory } from '@/types/monitoring'

export function AlertCenterModule() {
  const { activeOrganization } = useAuth()
  const alertsQuery = useAlerts({ organizationId: activeOrganization?.id, limit: 100 })
  const rulesQuery = useAlertRules(activeOrganization?.id)
  const actions = useAlertActions()

  const [ruleName, setRuleName] = useState('')
  const [ruleCategory, setRuleCategory] = useState<ChangeCategory>('pricing')
  const [comparisonMethod, setComparisonMethod] = useState('pct_drop_gte')
  const [threshold, setThreshold] = useState('10')
  const [autoResearch, setAutoResearch] = useState(false)

  if (alertsQuery.isLoading) {
    return <LoadingState label="Loading alert events and rules..." />
  }

  if (alertsQuery.isError) {
    return (
      <ErrorBanner
        message={alertsQuery.error?.message || 'Unable to load alerts'}
        onRetry={() => void alertsQuery.refetch()}
      />
    )
  }

  const alerts = Array.isArray(alertsQuery.data?.alerts) ? alertsQuery.data.alerts : []
  const rules = Array.isArray(rulesQuery.data) ? rulesQuery.data : []
  const canMutate = activeOrganization ? activeOrganization.role !== 'viewer' : false

  const openAlerts = alerts.filter((a) => a.status === 'open')
  const criticalAlerts = alerts.filter((a) => a.severity === 'critical' || a.severity === 'high')
  const ackAlerts = alerts.filter((a) => a.status === 'acknowledged')
  const resolvedAlerts = alerts.filter((a) => a.status === 'resolved')

  const handleCreateRule = (e: FormEvent) => {
    e.preventDefault()
    if (!activeOrganization || !ruleName.trim()) return
    const num = Number(threshold)
    actions.createRule.mutate(
      {
        organization_id: activeOrganization.id,
        rule_name: ruleName.trim(),
        change_category: ruleCategory,
        comparison_method: comparisonMethod,
        threshold_value: Number.isFinite(num) && comparisonMethod !== 'changed' ? num : null,
        cooldown_minutes: 60,
        auto_trigger_research: autoResearch,
        notification_channels: ['in_app', 'email'],
      },
      {
        onSuccess: () => {
          setRuleName('')
          setAutoResearch(false)
        },
      },
    )
  }

  const renderAlertList = (items: typeof alerts) => {
    if (items.length === 0) {
      return (
        <EmptyState
          icon={BellRing}
          badge="Alerts Clean"
          title="No alerts in this triage bucket"
          description="Alerts appear automatically when detected changes breach configured organization rules or baseline thresholds."
        />
      )
    }

    return (
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Alert & Evidence</TableHead>
            <TableHead>Severity</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Triggered</TableHead>
            <TableHead className="text-right">Triage</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((al) => (
            <TableRow key={al.id}>
              <TableCell className="text-xs">
                <p className="font-medium text-slate-100">{al.title}</p>
                <p className="mt-0.5 text-slate-300">{al.summary}</p>
                <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-slate-400">
                  {al.suppressed_count > 0 && (
                    <span>{al.suppressed_count} duplicate(s) suppressed</span>
                  )}
                  {al.research_execution_id && (
                    <Link to="/research" className="text-blue-400 hover:underline">
                      Spawned Research Run
                    </Link>
                  )}
                </div>
              </TableCell>
              <TableCell>
                <Badge
                  variant={
                    al.severity === 'critical' || al.severity === 'high' ? 'danger' : 'warning'
                  }
                >
                  {al.severity}
                </Badge>
              </TableCell>
              <TableCell>
                <Badge
                  variant={
                    al.status === 'resolved'
                      ? 'success'
                      : al.status === 'acknowledged'
                        ? 'muted'
                        : 'warning'
                  }
                >
                  {al.status}
                </Badge>
              </TableCell>
              <TableCell className="font-mono text-xs text-slate-400">
                {formatTimestamp(al.triggered_at)}
              </TableCell>
              <TableCell className="text-right">
                {canMutate && al.status !== 'resolved' && (
                  <div className="flex justify-end gap-1.5">
                    {al.status === 'open' && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => actions.acknowledge.mutate(al.id)}
                      >
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        Acknowledge
                      </Button>
                    )}
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        actions.resolve.mutate({ id: al.id, note: 'Reviewed in Alert Center' })
                      }
                    >
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                      Resolve
                    </Button>
                  </div>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-4">
        <StatCard
          label="Open Alerts"
          value={openAlerts.length}
          hint="Unacknowledged active triggers"
          icon={BellRing}
        />
        <StatCard
          label="High / Critical"
          value={criticalAlerts.length}
          hint="Urgent severity tier events"
          icon={AlertTriangle}
        />
        <StatCard
          label="Acknowledged"
          value={ackAlerts.length}
          hint="Assigned under active review"
          icon={Check}
        />
        <StatCard
          label="Resolved"
          value={resolvedAlerts.length}
          hint="Closed triage records"
          icon={CheckCircle2}
        />
      </div>

      <Tabs defaultValue="open">
        <TabsList>
          <TabsTrigger value="open">Open ({openAlerts.length})</TabsTrigger>
          <TabsTrigger value="critical">High / Critical ({criticalAlerts.length})</TabsTrigger>
          <TabsTrigger value="ack">Acknowledged ({ackAlerts.length})</TabsTrigger>
          <TabsTrigger value="resolved">Resolved ({resolvedAlerts.length})</TabsTrigger>
          <TabsTrigger value="history">All History ({alerts.length})</TabsTrigger>
          <TabsTrigger value="rules">Rules ({rules.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="open">
          <Card>
            <CardContent className="p-0">{renderAlertList(openAlerts)}</CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="critical">
          <Card>
            <CardContent className="p-0">{renderAlertList(criticalAlerts)}</CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="ack">
          <Card>
            <CardContent className="p-0">{renderAlertList(ackAlerts)}</CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="resolved">
          <Card>
            <CardContent className="p-0">{renderAlertList(resolvedAlerts)}</CardContent>
          </Card>
        </TabsContent>
        <TabsContent value="history">
          <Card>
            <CardContent className="p-0">{renderAlertList(alerts)}</CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="rules" className="space-y-4">
          {canMutate && (
            <Card>
              <CardHeader>
                <CardTitle>Create Alert Rule</CardTitle>
                <CardDescription>
                  Transparent threshold comparison over verified DetectedChange rows
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleCreateRule} className="grid gap-3 sm:grid-cols-4">
                  <div className="space-y-1 sm:col-span-2">
                    <Label htmlFor="rule-name">Rule Name</Label>
                    <Input
                      id="rule-name"
                      required
                      value={ruleName}
                      onChange={(e) => setRuleName(e.target.value)}
                      placeholder="e.g. Price Drop >= 10%"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label>Category</Label>
                    <Select
                      value={ruleCategory}
                      onValueChange={(v) => setRuleCategory(v as ChangeCategory)}
                    >
                      <SelectTrigger aria-label="Alert rule category">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="pricing">Pricing</SelectItem>
                        <SelectItem value="availability">Availability</SelectItem>
                        <SelectItem value="catalog">Catalog</SelectItem>
                        <SelectItem value="product">Product Specs</SelectItem>
                        <SelectItem value="data_quality">Data Quality</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label>Comparison & Threshold (%)</Label>
                    <div className="flex gap-2">
                      <Select value={comparisonMethod} onValueChange={setComparisonMethod}>
                        <SelectTrigger aria-label="Rule comparison method">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="pct_drop_gte">Drop % &gt;=</SelectItem>
                          <SelectItem value="abs_pct_gte">Abs % &gt;=</SelectItem>
                          <SelectItem value="changed">Any change</SelectItem>
                        </SelectContent>
                      </Select>
                      <Input
                        value={threshold}
                        onChange={(e) => setThreshold(e.target.value)}
                        aria-label="Rule threshold value"
                        className="w-20"
                      />
                    </div>
                  </div>
                  <div className="flex items-center justify-between sm:col-span-4">
                    <label className="flex items-center gap-2 text-xs text-slate-300">
                      <input
                        type="checkbox"
                        checked={autoResearch}
                        onChange={(e) => setAutoResearch(e.target.checked)}
                        className="accent-blue-500"
                      />
                      Trigger bounded follow-up research automatically
                    </label>
                    <Button type="submit" size="sm" disabled={actions.createRule.isPending}>
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      Add Rule
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Rule</TableHead>
                    <TableHead>Condition</TableHead>
                    <TableHead>Cooldown / Research</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rules.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell className="text-xs font-medium text-slate-100">
                        {r.rule_name}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-300">
                        {r.change_category} · {r.comparison_method} {r.threshold_value ?? ''}
                      </TableCell>
                      <TableCell className="text-xs text-slate-400">
                        {r.cooldown_minutes}m · Auto-research:{' '}
                        {r.auto_trigger_research ? 'Yes' : 'No'}
                      </TableCell>
                      <TableCell className="text-right">
                        {canMutate && (
                          <Button
                            type="button"
                            variant="outline"
                            size="icon"
                            aria-label={`Delete rule ${r.rule_name}`}
                            onClick={() => actions.deleteRule.mutate(r.id)}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-red-400" aria-hidden="true" />
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
