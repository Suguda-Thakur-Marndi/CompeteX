import { useState } from 'react'
import { ExternalLink, RefreshCw, ShieldAlert } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAuth } from '@/hooks/useAuth'
import {
  useMarketAnomalies,
  useScanAnomalies,
  useUpdateAnomalyStatus,
} from '@/hooks/useForecasting'
import { formatTimestamp } from '@/lib/utils'
import { AnomalySeverityBadge } from '@/modules/forecasting/ForecastBadges'
import type { AnomalyStatus } from '@/types/forecasting'

export function AnomalyCenterModule() {
  const { activeOrganization } = useAuth()
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [severityFilter, setSeverityFilter] = useState<string>('all')

  const anomaliesQuery = useMarketAnomalies({
    organizationId: activeOrganization?.id,
    status: statusFilter,
    severity: severityFilter,
  })
  const scanMutation = useScanAnomalies()
  const updateStatus = useUpdateAnomalyStatus()

  if (anomaliesQuery.isLoading) {
    return <LoadingState label="Loading market and data quality anomalies..." />
  }
  if (anomaliesQuery.isError) {
    return (
      <ErrorBanner
        message={anomaliesQuery.error?.message || 'Failed to load anomalies'}
        onRetry={() => void anomaliesQuery.refetch()}
      />
    )
  }

  const anomalies = anomaliesQuery.data ?? []

  const triage = (anomalyId: string, status: AnomalyStatus) => {
    updateStatus.mutate({
      anomalyId,
      organizationId: activeOrganization?.id,
      status,
    })
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldAlert className="h-4 w-4 text-rose-400" />
              Statistical & Quality Anomaly Center
            </CardTitle>
            <CardDescription>
              Separates true market spikes/drops/divergences from zero-price or invalid quality errors.
            </CardDescription>
          </div>
          <Button
            size="sm"
            onClick={() => scanMutation.mutate(activeOrganization?.id)}
            disabled={scanMutation.isPending}
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            {scanMutation.isPending ? 'Scanning...' : 'Scan Observations'}
          </Button>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-3">
          <div className="w-44">
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger aria-label="Filter anomaly status">
                <SelectValue placeholder="Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All statuses</SelectItem>
                <SelectItem value="open">Open</SelectItem>
                <SelectItem value="acknowledged">Acknowledged</SelectItem>
                <SelectItem value="resolved">Resolved</SelectItem>
                <SelectItem value="dismissed">Dismissed</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="w-44">
            <Select value={severityFilter} onValueChange={setSeverityFilter}>
              <SelectTrigger aria-label="Filter anomaly severity">
                <SelectValue placeholder="Severity" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All severities</SelectItem>
                <SelectItem value="critical">Critical</SelectItem>
                <SelectItem value="high">High</SelectItem>
                <SelectItem value="medium">Medium</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      {anomalies.length === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title="No anomalies recorded matching current filters"
          description="Run Scan Observations above to evaluate persisted price histories via rolling z-score, MAD, divergence, and quality guards."
        />
      ) : (
        <div className="space-y-3">
          {anomalies.map((a) => (
            <Card key={a.id}>
              <CardContent className="space-y-3 p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-slate-100">
                        {a.anomaly_type}
                      </span>
                      <AnomalySeverityBadge severity={a.severity} />
                      <Badge variant="muted">{a.status}</Badge>
                    </div>
                    <p className="text-sm font-medium text-slate-100">{a.summary}</p>
                    <p className="text-xs text-slate-400">{a.explanation}</p>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {a.status === 'open' && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => triage(a.id, 'acknowledged')}
                      >
                        Acknowledge
                      </Button>
                    )}
                    {a.status !== 'resolved' && (
                      <Button size="sm" variant="outline" onClick={() => triage(a.id, 'resolved')}>
                        Resolve
                      </Button>
                    )}
                    {a.status !== 'dismissed' && (
                      <Button size="sm" variant="ghost" onClick={() => triage(a.id, 'dismissed')}>
                        Dismiss
                      </Button>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-4 border-t border-border pt-2 text-xs text-slate-400">
                  <span>
                    Observed: {a.observed_price} {a.currency_code}
                  </span>
                  {a.reference_median && (
                    <span>
                      Median Ref: {a.reference_median} {a.currency_code}
                    </span>
                  )}
                  {a.z_score && <span>Z-Score: {a.z_score}</span>}
                  {a.mad_score && <span>MAD: {a.mad_score}</span>}
                  <span>Method: {a.detection_method}</span>
                  <span>Observed At: {formatTimestamp(a.observed_at)}</span>
                  {a.source_url && (
                    <a
                      href={a.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-blue-400 hover:underline"
                    >
                      Source <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
