import { Link, useParams } from 'react-router-dom'
import { Activity, AlertTriangle, Clock, Cpu, ShieldAlert } from 'lucide-react'
import { StatCard } from '@/components/StatCard'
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
import {
  useAutonomousExecutionDetail,
  useExecutionGovernanceStatus,
  useExecutionTrace,
} from '@/hooks/useAutonomousResearch'
import { ApprovalTypeBadge } from '@/modules/autonomous_research/AutonomousBadges'

export function ExecutionMonitorPanel() {
  const { id } = useParams<{ id: string }>()
  const detailQuery = useAutonomousExecutionDetail(id)
  const traceQuery = useExecutionTrace(id)
  const govQuery = useExecutionGovernanceStatus(id)

  if (detailQuery.isLoading || traceQuery.isLoading) {
    return <LoadingState label="Loading real-time execution checkpoint & agent trace..." />
  }
  if (detailQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load execution telemetry"
        message={detailQuery.error.message}
        onRetry={() => void detailQuery.refetch()}
      />
    )
  }
  if (traceQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load execution trace"
        message={traceQuery.error.message}
        onRetry={() => void traceQuery.refetch()}
      />
    )
  }

  const ex = detailQuery.data!
  const trace = traceQuery.data!
  const gov = govQuery.data

  return (
    <div className="space-y-6">
      {/* Pending Approval Gate Alert */}
      {gov && gov.pending_approvals.length > 0 && (
        <Card className="border-amber-500/40 bg-amber-950/20" role="status">
          <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" aria-hidden="true" />
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-medium text-amber-100">
                    Workflow Paused at Gate: {gov.pending_gate_node || 'approval_gate'}
                  </p>
                  <ApprovalTypeBadge approvalType={gov.pending_approvals[0].approval_type} />
                </div>
                <p className="text-xs text-amber-200/80">{gov.pending_approvals[0].summary}</p>
              </div>
            </div>
            <Button asChild size="sm">
              <Link to={`/autonomous-research/approvals/${gov.pending_approvals[0].id}`}>
                Review & Decide
              </Link>
            </Button>
          </CardContent>
        </Card>
      )}

      {ex.error_summary && (
        <Card className="border-red-500/40 bg-red-950/20">
          <CardContent className="flex items-start gap-3 p-4 text-xs text-red-200">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" aria-hidden="true" />
            <div>
              <p className="font-medium">Execution Notice / Failure Summary</p>
              <p className="mt-0.5 text-red-200/85">{ex.error_summary}</p>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Server-Persisted Progress & Budget Utilization */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Persisted Progress"
          value={`${ex.progress_percent}%`}
          hint={`Current stage: ${ex.current_node || 'initializing'}`}
          icon={Activity}
        />
        <StatCard
          label="Agent Iterations"
          value={`${ex.iterations_used} / ${ex.max_iterations}`}
          hint={`${ex.retries_used} / ${ex.max_retries} retries used`}
          icon={Cpu}
        />
        <StatCard
          label="Tool Calls & Tokens"
          value={`${ex.collection_tasks_used} / ${ex.max_collection_tasks}`}
          hint={`${ex.total_tokens.toLocaleString()} / ${ex.max_tokens.toLocaleString()} tokens`}
          icon={Clock}
        />
        <StatCard
          label="Verified Observations"
          value={ex.verified_observations_count}
          hint={
            ex.estimated_cost_usd
              ? `Est. cost $${Number(ex.estimated_cost_usd).toFixed(4)}`
              : 'Cost tracking ready'
          }
          icon={ShieldAlert}
        />
      </div>

      {/* Checkpoint State */}
      {gov && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">LangGraph Checkpoint & Node State</CardTitle>
            <CardDescription>
              {gov.has_checkpoint
                ? `Persisted checkpoint at step ${gov.checkpoint_step ?? '-'} · Completed agents: ${gov.completed_agents.join(', ') || 'None yet'}`
                : 'No durable graph checkpoint recorded yet.'}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {Object.entries(gov.node_statuses).length === 0 ? (
              <p className="text-xs text-slate-400">
                Selected agents: {ex.selected_agents.join(', ') || 'Awaiting planner output'}
              </p>
            ) : (
              Object.entries(gov.node_statuses).map(([node, st]) => (
                <Badge
                  key={node}
                  variant={st === 'completed' ? 'success' : st === 'failed' ? 'danger' : 'muted'}
                >
                  {node}: {st}
                </Badge>
              ))
            )}
          </CardContent>
        </Card>
      )}

      {/* Agent Runs Table */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Agent Execution Steps ({trace.agent_runs.length})</CardTitle>
          <CardDescription>Actual per-agent telemetry recorded in PostgreSQL.</CardDescription>
        </CardHeader>
        <CardContent>
          {trace.agent_runs.length === 0 ? (
            <p className="text-xs text-slate-400">No agent runs executed yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Agent</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Attempt</TableHead>
                    <TableHead>Tokens</TableHead>
                    <TableHead>Duration</TableHead>
                    <TableHead>Task / Error</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {trace.agent_runs.map((run) => (
                    <TableRow key={run.id}>
                      <TableCell className="font-medium text-slate-100">
                        {run.agent_name}
                        <span className="block font-mono text-[10px] text-slate-400">
                          {run.node_name}
                        </span>
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant={
                            run.status === 'completed'
                              ? 'success'
                              : run.status === 'failed'
                                ? 'danger'
                                : 'muted'
                          }
                        >
                          {run.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="font-mono text-xs">{run.attempt_number}</TableCell>
                      <TableCell className="font-mono text-xs">
                        {run.total_tokens.toLocaleString()}
                      </TableCell>
                      <TableCell className="font-mono text-xs">
                        {run.duration_ms !== null ? `${run.duration_ms} ms` : '-'}
                      </TableCell>
                      <TableCell className="max-w-xs text-xs text-slate-300">
                        {run.error_message ? (
                          <span className="text-red-300">{run.error_message}</span>
                        ) : (
                          run.current_task || '-'
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Audit & Event Timeline */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Execution & Governance Events</CardTitle>
          <CardDescription>Sanitized chronological audit trail ({trace.audit_events.length}).</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {trace.audit_events.length === 0 ? (
            <p className="text-xs text-slate-400">No events emitted yet.</p>
          ) : (
            trace.audit_events.map((ev) => (
              <div
                key={ev.id}
                className="flex flex-col gap-1 rounded border border-border/70 bg-[#0b1220] px-3 py-2 text-xs sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0 flex items-center gap-2">
                  <Badge variant="muted" className="shrink-0 font-mono text-[10px]">
                    {ev.event_type}
                  </Badge>
                  <span className="text-slate-200">{ev.message}</span>
                </div>
                <span className="shrink-0 font-mono text-[11px] text-slate-500">
                  {new Date(ev.created_at).toLocaleString()}
                </span>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  )
}
