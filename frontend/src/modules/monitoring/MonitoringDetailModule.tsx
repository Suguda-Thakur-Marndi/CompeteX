import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, ExternalLink, Play, ShieldAlert } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useMonitoringActions, useMonitoringDetail } from '@/hooks/useMonitoring'
import { formatTimestamp } from '@/lib/utils'

export function MonitoringDetailModule() {
  const { id } = useParams<{ id: string }>()
  const detailQuery = useMonitoringDetail(id)
  const actions = useMonitoringActions()

  if (detailQuery.isLoading) {
    return <LoadingState label="Loading monitoring execution details..." />
  }

  if (detailQuery.isError) {
    return (
      <ErrorBanner
        message={detailQuery.error?.message || 'Unable to load monitoring configuration detail'}
        onRetry={() => void detailQuery.refetch()}
      />
    )
  }

  const detail = detailQuery.data
  if (!detail || !detail.configuration) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Monitoring configuration not found"
        description="Verify the monitoring ID or return to the Monitoring Center."
        action={
          <Button asChild size="sm">
            <Link to="/monitoring">Back to Monitoring Center</Link>
          </Button>
        }
      />
    )
  }

  const cfg = detail.configuration
  const executions = detail.recent_executions ?? []
  const changes = detail.recent_changes ?? []
  const checkpoints = detail.checkpoints ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button asChild variant="outline" size="sm">
            <Link to="/monitoring">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              All Monitors
            </Link>
          </Button>
          <div>
            <h2 className="text-lg font-semibold text-slate-100">{cfg.name}</h2>
            <p className="font-mono text-xs text-slate-400">
              {cfg.target_type} · {cfg.frequency} · Sources:{' '}
              {cfg.selected_sources.join(', ') || 'internal observations'}
            </p>
          </div>
        </div>
        <Button
          type="button"
          size="sm"
          disabled={actions.runNow.isPending}
          onClick={() => actions.runNow.mutate(cfg.id)}
        >
          <Play className="h-3.5 w-3.5" aria-hidden="true" />
          Run Now
        </Button>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Schedule State</p>
            <p className="mt-1 font-mono text-sm font-semibold text-slate-100">{cfg.status}</p>
            <p className="mt-1 text-xs text-slate-400">
              Next run: {cfg.next_run_at ? formatTimestamp(cfg.next_run_at) : 'Manual'}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Last Successful Run</p>
            <p className="mt-1 font-mono text-sm font-semibold text-slate-100">
              {cfg.last_success_at ? formatTimestamp(cfg.last_success_at) : '—'}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              Retries: {cfg.max_retries} · Timeout: {cfg.timeout_seconds}s
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-slate-400">Checkpoints Stored</p>
            <p className="mt-1 font-mono text-sm font-semibold text-slate-100">
              {checkpoints.length}
            </p>
            {cfg.last_error_summary && (
              <p className="mt-1 text-xs text-amber-300">{cfg.last_error_summary}</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Execution Timeline & Source Health</CardTitle>
          <CardDescription>Runs, collection job counts, errors, and alerts produced</CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {executions.length === 0 ? (
            <p className="p-6 text-xs text-slate-400">No executions recorded for this monitor yet.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Trigger / Status</TableHead>
                  <TableHead>Changes / Alerts / Research</TableHead>
                  <TableHead>Source Health</TableHead>
                  <TableHead>Started</TableHead>
                  <TableHead>Errors</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {executions.map((ex) => (
                  <TableRow key={ex.id}>
                    <TableCell className="text-xs">
                      <Badge
                        variant={
                          ex.status === 'completed'
                            ? 'success'
                            : ex.status === 'failed'
                              ? 'danger'
                              : 'warning'
                        }
                      >
                        {ex.status}
                      </Badge>
                      <span className="ml-2 font-mono text-slate-400">{ex.trigger_mode}</span>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                      {ex.changes_detected_count} chg · {ex.alerts_generated_count} alert ·{' '}
                      {ex.research_triggered_count} res
                    </TableCell>
                    <TableCell className="text-xs text-slate-300">
                      {Object.entries(ex.source_health ?? {})
                        .map(([k, v]) => `${k}: ${v}`)
                        .join(', ') || '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400">
                      {ex.started_at ? formatTimestamp(ex.started_at) : 'Queued'}
                    </TableCell>
                    <TableCell className="text-xs text-amber-300">
                      {ex.error_summary || '—'}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Detected Changes & Evidence References</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {changes.length === 0 ? (
            <p className="p-6 text-xs text-slate-400">No changes detected by this monitor yet.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Category / Severity</TableHead>
                  <TableHead>Summary</TableHead>
                  <TableHead>Delta</TableHead>
                  <TableHead>Evidence</TableHead>
                  <TableHead>Detected At</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {changes.map((ch) => (
                  <TableRow key={ch.id}>
                    <TableCell className="text-xs">
                      <Badge variant="muted">{ch.change_category}</Badge>{' '}
                      <Badge variant={ch.severity === 'critical' || ch.severity === 'high' ? 'danger' : 'warning'}>
                        {ch.severity}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs text-slate-200">{ch.summary}</TableCell>
                    <TableCell className="font-mono text-xs text-blue-300">
                      {ch.percentage_diff ? `${ch.percentage_diff}%` : ch.absolute_diff ?? '—'}
                    </TableCell>
                    <TableCell className="text-xs">
                      {ch.source_url ? (
                        <a
                          href={ch.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-blue-400 hover:underline"
                        >
                          Source
                          <ExternalLink className="h-3 w-3" aria-hidden="true" />
                        </a>
                      ) : (
                        ch.evidence_ref || '—'
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400">
                      {formatTimestamp(ch.detected_at)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
