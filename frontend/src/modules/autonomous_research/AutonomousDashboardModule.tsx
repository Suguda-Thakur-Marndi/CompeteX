import { Link } from 'react-router-dom'
import {
  Activity,
  ArrowRight,
  Bot,
  CheckCircle2,
  FolderKanban,
  Plus,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { StatCard } from '@/components/StatCard'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useAuth } from '@/hooks/useAuth'
import { useAutonomousDashboard } from '@/hooks/useAutonomousResearch'
import {
  AutonomousExecutionStatusBadge,
  ClassificationLegend,
  PriorityBadge,
  RecommendationApprovalBadge,
} from '@/modules/autonomous_research/AutonomousBadges'

export function AutonomousDashboardModule() {
  const { activeOrganizationId, activeOrganization } = useAuth()
  const dashboardQuery = useAutonomousDashboard(activeOrganizationId)
  const isViewer = activeOrganization?.role === 'viewer'

  if (!activeOrganizationId) {
    return (
      <EmptyState
        icon={Bot}
        title="No organization workspace selected"
        description="Select or create an organization in the left navigation bar to inspect autonomous research telemetry."
      />
    )
  }

  if (dashboardQuery.isLoading) {
    return <LoadingState label="Loading autonomous research telemetry..." />
  }

  if (dashboardQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load autonomous research dashboard"
        message={dashboardQuery.error.message}
        onRetry={() => void dashboardQuery.refetch()}
      />
    )
  }

  const d = dashboardQuery.data!
  const isCompletelyEmpty =
    d.total_projects === 0 && d.recent_executions.length === 0 && d.pending_approvals === 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <ClassificationLegend />
        <div className="flex flex-wrap items-center gap-2">
          <Button asChild variant="outline" size="sm">
            <Link to="/autonomous-research/projects">
              <FolderKanban className="h-3.5 w-3.5" aria-hidden="true" />
              Projects
            </Link>
          </Button>
          <Button asChild variant="outline" size="sm">
            <Link to="/autonomous-research/approvals">
              <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
              Approval Inbox ({d.pending_approvals})
            </Link>
          </Button>
          {!isViewer && (
            <Button asChild size="sm">
              <Link to="/autonomous-research/new">
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                New Research Objective
              </Link>
            </Button>
          )}
        </div>
      </div>

      {/* Primary KPI Grid sourced strictly from PostgreSQL aggregates */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <StatCard
          label="Research Projects"
          value={d.total_projects}
          hint={`${d.active_projects} active · ${d.archived_projects} archived`}
          icon={FolderKanban}
        />
        <StatCard
          label="Active Executions"
          value={d.active_executions}
          hint={`${d.paused_executions} paused · ${d.awaiting_approval_executions} awaiting`}
          icon={Activity}
        />
        <StatCard
          label="Pending Approvals"
          value={d.pending_approvals}
          hint="Human gate reviews open"
          icon={ShieldAlert}
        />
        <StatCard
          label="Completed Runs"
          value={d.completed_executions}
          hint={`${d.partially_completed_executions} partial`}
          icon={CheckCircle2}
        />
        <StatCard
          label="Failed / Cancelled"
          value={d.failed_executions + d.cancelled_executions}
          hint={`${d.failed_executions} failed · ${d.cancelled_executions} cancelled`}
          icon={XCircle}
        />
      </div>

      {isCompletelyEmpty ? (
        <EmptyState
          icon={Bot}
          badge="0 Autonomous Runs"
          title="No autonomous competitive research yet"
          description="Create an autonomous research project and objective to configure conditional 9-agent planning, server-bounded collection, Phase 7 simulations, and HITL approvals."
          action={
            !isViewer ? (
              <Button asChild>
                <Link to="/autonomous-research/new">
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  Launch First Objective
                </Link>
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* Evidence Coverage & 4-Class Taxonomy */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <ShieldCheck className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                  Evidence Coverage & Epistemic Counts
                </CardTitle>
                <CardDescription>
                  Observed vs. calculated vs. assumed vs. non-factual LLM interpretation breakdown.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                  <div className="rounded-md border border-border bg-[#0b1220] p-3">
                    <p className="text-slate-400">Verified QA</p>
                    <p className="mt-1 font-mono text-lg font-semibold text-emerald-300 tabular-nums">
                      {d.evidence_coverage.verified_findings}
                    </p>
                  </div>
                  <div className="rounded-md border border-border bg-[#0b1220] p-3">
                    <p className="text-slate-400">Needs Review</p>
                    <p className="mt-1 font-mono text-lg font-semibold text-amber-300 tabular-nums">
                      {d.evidence_coverage.needs_review_findings}
                    </p>
                  </div>
                  <div className="rounded-md border border-border bg-[#0b1220] p-3">
                    <p className="text-slate-400">Rejected QA</p>
                    <p className="mt-1 font-mono text-lg font-semibold text-red-300 tabular-nums">
                      {d.evidence_coverage.rejected_findings}
                    </p>
                  </div>
                  <div className="rounded-md border border-border bg-[#0b1220] p-3">
                    <p className="text-slate-400">Evidence Links</p>
                    <p className="mt-1 font-mono text-lg font-semibold text-blue-300 tabular-nums">
                      {d.evidence_coverage.total_evidence_links}
                    </p>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  {Object.entries(d.evidence_coverage.by_classification).map(([cls, count]) => (
                    <div
                      key={cls}
                      className="flex items-center justify-between rounded border border-border/70 bg-[#0d1524] px-2.5 py-2"
                    >
                      <span className="truncate font-mono text-[10px] text-slate-300">{cls}</span>
                      <span className="font-mono font-semibold text-slate-100 tabular-nums">
                        {count}
                      </span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            {/* Research Confidence Distribution */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Research Confidence Distribution</CardTitle>
                <CardDescription>
                  Computed deterministically across persisted findings (unavailable when empty).
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {d.confidence_distribution.average_confidence === null ? (
                  <p className="rounded-md border border-dashed border-border p-4 text-xs text-slate-400">
                    Confidence distribution unavailable — no findings persisted yet for this
                    organization.
                  </p>
                ) : (
                  <div className="space-y-3">
                    <div className="flex items-baseline justify-between">
                      <span className="text-xs text-slate-400">Mean Finding Confidence</span>
                      <span className="font-mono text-xl font-semibold text-slate-100 tabular-nums">
                        {(Number(d.confidence_distribution.average_confidence) * 100).toFixed(1)}%
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-3 text-xs">
                      <div className="rounded-md border border-emerald-500/20 bg-emerald-950/20 p-3">
                        <p className="text-emerald-300">High (&ge; 0.80)</p>
                        <p className="mt-1 font-mono text-lg font-semibold text-slate-100 tabular-nums">
                          {d.confidence_distribution.high_count}
                        </p>
                      </div>
                      <div className="rounded-md border border-amber-500/20 bg-amber-950/20 p-3">
                        <p className="text-amber-300">Medium (0.50–0.79)</p>
                        <p className="mt-1 font-mono text-lg font-semibold text-slate-100 tabular-nums">
                          {d.confidence_distribution.medium_count}
                        </p>
                      </div>
                      <div className="rounded-md border border-red-500/20 bg-red-950/20 p-3">
                        <p className="text-red-300">Low (&lt; 0.50)</p>
                        <p className="mt-1 font-mono text-lg font-semibold text-slate-100 tabular-nums">
                          {d.confidence_distribution.low_count}
                        </p>
                      </div>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* Recent Research Executions */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Recent Autonomous Executions</CardTitle>
                <CardDescription>Persisted multi-agent workflows and checkpoints.</CardDescription>
              </CardHeader>
              <CardContent>
                {d.recent_executions.length === 0 ? (
                  <p className="text-xs text-slate-400">No executions launched yet.</p>
                ) : (
                  <div className="space-y-2.5">
                    {d.recent_executions.slice(0, 6).map((ex) => (
                      <Link
                        key={ex.id}
                        to={`/autonomous-research/${ex.id}`}
                        className="flex flex-col gap-2 rounded-md border border-border bg-[#0b1220] p-3 transition-colors hover:border-blue-500/40 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="min-w-0 space-y-1">
                          <p className="truncate text-sm font-medium text-slate-100">
                            {ex.objective}
                          </p>
                          <p className="font-mono text-[11px] text-slate-400">
                            {ex.target_countries.join(', ') || 'US'} · depth={ex.research_depth} ·
                            node={ex.current_node || '-'} · {ex.progress_percent}%
                          </p>
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <AutonomousExecutionStatusBadge status={ex.status} />
                          <ArrowRight className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                        </div>
                      </Link>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Latest Actionable Recommendations */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Latest Strategic Recommendations</CardTitle>
                <CardDescription>
                  Decision proposals grounded in Phase 7 simulations & Phase 9 forecasts.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {d.latest_recommendations.length === 0 ? (
                  <p className="text-xs text-slate-400">No strategic recommendations persisted yet.</p>
                ) : (
                  <div className="space-y-2.5">
                    {d.latest_recommendations.slice(0, 5).map((rec) => (
                      <Link
                        key={rec.id}
                        to={`/autonomous-research/${rec.execution_id}/recommendations`}
                        className="block rounded-md border border-border bg-[#0b1220] p-3 transition-colors hover:border-blue-500/40"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm font-medium text-slate-100">{rec.title}</p>
                          <div className="flex items-center gap-1.5">
                            <PriorityBadge priority={rec.priority} />
                            <RecommendationApprovalBadge status={rec.approval_status} />
                          </div>
                        </div>
                        <p className="mt-1 line-clamp-2 text-xs text-slate-400">
                          {rec.action_summary}
                        </p>
                      </Link>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Recent Audit Events */}
          {d.recent_activity.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Recent Audit & Governance Activity</CardTitle>
                <CardDescription>Sanitized execution and approval lifecycle trace.</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2">
                {d.recent_activity.slice(0, 8).map((ev) => (
                  <div
                    key={ev.id}
                    className="flex flex-col gap-1 rounded border border-border/60 bg-[#0b1220] px-3 py-2 text-xs sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 flex items-center gap-2">
                      <Badge variant="muted" className="shrink-0 font-mono text-[10px]">
                        {ev.event_type}
                      </Badge>
                      <span className="truncate text-slate-200">{ev.message}</span>
                    </div>
                    <span className="shrink-0 font-mono text-[11px] text-slate-500">
                      {new Date(ev.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  )
}
