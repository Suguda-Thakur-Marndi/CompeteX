import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  Archive,
  ArrowRight,
  CheckCircle2,
  ClipboardList,
  Play,
  Plus,
  Sparkles,
} from 'lucide-react'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useAuth } from '@/hooks/useAuth'
import {
  useApproveExecutionPlan,
  useArchiveAutonomousProject,
  useAutonomousProjectDetail,
  useGenerateExecutionPlan,
  useStartAutonomousExecution,
} from '@/hooks/useAutonomousResearch'
import {
  AutonomousExecutionStatusBadge,
  PlanApprovalBadge,
} from '@/modules/autonomous_research/AutonomousBadges'

export function ProjectDetailModule() {
  const { projectId } = useParams<{ projectId: string }>()
  const navigate = useNavigate()
  const { activeOrganization } = useAuth()
  const isViewer = activeOrganization?.role === 'viewer'
  const [actionError, setActionError] = useState<string | null>(null)

  const detailQuery = useAutonomousProjectDetail(projectId)
  const genPlanMut = useGenerateExecutionPlan()
  const approvePlanMut = useApproveExecutionPlan()
  const launchMut = useStartAutonomousExecution()
  const archiveMut = useArchiveAutonomousProject()

  if (detailQuery.isLoading) {
    return <LoadingState label="Loading autonomous project details..." />
  }
  if (detailQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load project details"
        message={detailQuery.error.message}
        onRetry={() => void detailQuery.refetch()}
      />
    )
  }

  const p = detailQuery.data!
  const latestPlan = p.plans[0]

  async function handleGeneratePlan() {
    if (!projectId) return
    setActionError(null)
    try {
      await genPlanMut.mutateAsync({ projectId, payload: { objective_id: p.active_objective?.id } })
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to generate execution plan')
    }
  }

  async function handleApprovePlan(planId: string) {
    setActionError(null)
    try {
      await approvePlanMut.mutateAsync({ planId, reason: 'Approved in project workspace' })
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to approve plan')
    }
  }

  async function handleLaunch(planId?: string) {
    if (!projectId) return
    setActionError(null)
    try {
      const exec = await launchMut.mutateAsync({
        projectId,
        payload: {
          objective_id: p.active_objective?.id,
          execution_plan_id: planId,
        },
      })
      navigate(`/autonomous-research/${exec.id}/execution`)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to launch execution')
    }
  }

  async function handleArchive() {
    if (!projectId) return
    setActionError(null)
    try {
      await archiveMut.mutateAsync(projectId)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to archive project')
    }
  }

  return (
    <div className="space-y-6">
      {actionError && <ErrorBanner title="Project action failed" message={actionError} />}

      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle className="text-lg">{p.name}</CardTitle>
                <Badge variant={p.status === 'active' ? 'success' : 'muted'}>{p.status}</Badge>
                {p.pending_approvals_count > 0 && (
                  <Badge variant="warning">{p.pending_approvals_count} pending approvals</Badge>
                )}
              </div>
              <CardDescription className="font-mono text-xs">{p.slug}</CardDescription>
            </div>
            {!isViewer && (
              <div className="flex flex-wrap items-center gap-2">
                <Button asChild variant="outline" size="sm">
                  <Link to={`/autonomous-research/new?projectId=${p.id}`}>
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    Revise Objective
                  </Link>
                </Button>
                {p.status === 'active' && (
                  <>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={genPlanMut.isPending}
                      onClick={handleGeneratePlan}
                    >
                      <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                      {genPlanMut.isPending ? 'Planning...' : 'Generate Plan'}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      disabled={launchMut.isPending}
                      onClick={() => handleLaunch(latestPlan?.id)}
                    >
                      <Play className="h-3.5 w-3.5" aria-hidden="true" />
                      {launchMut.isPending ? 'Launching...' : 'Launch Research'}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={archiveMut.isPending}
                      onClick={handleArchive}
                    >
                      <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                      Archive
                    </Button>
                  </>
                )}
              </div>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {p.description && <p className="text-sm text-slate-300">{p.description}</p>}
          <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            <div className="rounded-md border border-border bg-[#0b1220] p-3">
              <p className="text-slate-400">Target Markets</p>
              <p className="mt-1 font-mono text-slate-100">
                {p.target_markets.join(', ') || 'None specified'}
              </p>
            </div>
            <div className="rounded-md border border-border bg-[#0b1220] p-3">
              <p className="text-slate-400">Product Categories</p>
              <p className="mt-1 font-mono text-slate-100">
                {p.product_categories.join(', ') || 'Any category'}
              </p>
            </div>
            <div className="rounded-md border border-border bg-[#0b1220] p-3">
              <p className="text-slate-400">Approval Policy</p>
              <p className="mt-1 font-mono text-slate-100">
                Plan Gate: {p.require_plan_approval ? 'Required' : 'Auto'} · Action Gate:{' '}
                {p.require_action_approval ? 'Required' : 'Off'}
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Active Objective */}
      {p.active_objective && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Active Objective (v{p.active_objective.version}) — {p.active_objective.title}
            </CardTitle>
            <CardDescription>
              Depth: {p.active_objective.research_depth} · Countries:{' '}
              {p.active_objective.target_countries.join(', ')}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-sm text-slate-300">
            <p>{p.active_objective.objective_text}</p>
            {p.active_objective.competitor_hints.length > 0 && (
              <p className="text-xs text-slate-400">
                Competitor hints: {p.active_objective.competitor_hints.join(', ')}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      {/* Draft & Historical Execution Plans */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ClipboardList className="h-4 w-4 text-blue-400" aria-hidden="true" />
            Execution Plans ({p.plans.length})
          </CardTitle>
          <CardDescription>Agent 1 deterministic research plans and approval states.</CardDescription>
        </CardHeader>
        <CardContent>
          {p.plans.length === 0 ? (
            <p className="text-xs text-slate-400">
              No execution plans generated yet. Use &ldquo;Generate Plan&rdquo; to preview agent
              selection and connector prerequisites before execution.
            </p>
          ) : (
            <div className="space-y-3">
              {p.plans.map((pl) => (
                <div
                  key={pl.id}
                  className="rounded-md border border-border bg-[#0b1220] p-4 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-sm font-medium text-slate-100">
                        Plan v{pl.version}: {pl.interpreted_objective}
                      </p>
                      <p className="font-mono text-[11px] text-slate-400">
                        Agents: {pl.selected_agents.join(', ')} · Sources:{' '}
                        {pl.selected_sources.join(', ') || 'DB fallback only'}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <PlanApprovalBadge status={pl.approval_status} />
                      {!isViewer && pl.approval_status === 'pending' && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={approvePlanMut.isPending}
                          onClick={() => handleApprovePlan(pl.id)}
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          Approve Plan
                        </Button>
                      )}
                    </div>
                  </div>
                  {pl.missing_information.length > 0 && (
                    <div className="rounded border border-amber-500/30 bg-amber-950/20 px-3 py-2 text-xs text-amber-200">
                      Missing / Prerequisites: {pl.missing_information.join(' | ')}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Previous Executions */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Execution History ({p.executions.length})</CardTitle>
          <CardDescription>Click any run to monitor agents, inspect findings, or export PDF/JSON.</CardDescription>
        </CardHeader>
        <CardContent>
          {p.executions.length === 0 ? (
            <p className="text-xs text-slate-400">No executions launched for this project yet.</p>
          ) : (
            <div className="space-y-2">
              {p.executions.map((ex) => (
                <Link
                  key={ex.id}
                  to={`/autonomous-research/${ex.id}`}
                  className="flex flex-col gap-2 rounded-md border border-border bg-[#0b1220] p-3 transition-colors hover:border-blue-500/40 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <p className="truncate text-sm font-medium text-slate-100">{ex.objective}</p>
                    <p className="font-mono text-[11px] text-slate-400">
                      {ex.id.slice(0, 8)} · depth={ex.research_depth} · node={ex.current_node || '-'} ·{' '}
                      {ex.progress_percent}% · findings verified={ex.verified_observations_count}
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
    </div>
  )
}
