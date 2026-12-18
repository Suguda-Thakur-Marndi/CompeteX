import { Link, NavLink, Outlet, useParams } from 'react-router-dom'
import {
  Activity,
  CheckCircle2,
  ClipboardList,
  Database,
  Eye,
  FileText,
  PauseCircle,
  Play,
  ShieldAlert,
  XCircle,
} from 'lucide-react'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useAuth } from '@/hooks/useAuth'
import {
  useApproveExecutionPlan,
  useAutonomousExecutionDetail,
  useExecutionControlActions,
  useExecutionGovernanceStatus,
} from '@/hooks/useAutonomousResearch'
import {
  AutonomousExecutionStatusBadge,
  PlanApprovalBadge,
} from '@/modules/autonomous_research/AutonomousBadges'
import { cn } from '@/lib/utils'

export function ExecutionWorkspaceShell() {
  const { id } = useParams<{ id: string }>()
  const { activeOrganization } = useAuth()
  const isViewer = activeOrganization?.role === 'viewer'

  const detailQuery = useAutonomousExecutionDetail(id)
  const govQuery = useExecutionGovernanceStatus(id)
  const controls = useExecutionControlActions(id || '')

  if (detailQuery.isLoading) {
    return <LoadingState label="Loading autonomous execution workspace..." />
  }
  if (detailQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load execution"
        message={detailQuery.error.message}
        onRetry={() => void detailQuery.refetch()}
      />
    )
  }

  const ex = detailQuery.data!
  const gov = govQuery.data

  const navTabs = [
    { to: `/autonomous-research/${ex.id}`, label: 'Plan & Overview', icon: ClipboardList, end: true },
    { to: `/autonomous-research/${ex.id}/execution`, label: 'Execution Monitor', icon: Activity },
    {
      to: `/autonomous-research/${ex.id}/findings`,
      label: `Findings (${ex.findings_count})`,
      icon: Eye,
    },
    {
      to: `/autonomous-research/${ex.id}/evidence`,
      label: `Evidence (${ex.evidence_links_count})`,
      icon: Database,
    },
    {
      to: `/autonomous-research/${ex.id}/recommendations`,
      label: `Recommendations & Reports (${ex.recommendations_count})`,
      icon: FileText,
    },
    {
      to: `/autonomous-research/${ex.id}/approvals`,
      label: `Approvals (${ex.pending_approvals_count})`,
      icon: ShieldAlert,
    },
  ]

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0 space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <AutonomousExecutionStatusBadge status={ex.status} />
                <Badge variant="muted" className="font-mono text-[11px]">
                  {ex.workflow_version}
                </Badge>
                <Badge variant="default" className="font-mono text-[11px]">
                  {ex.target_countries.join(', ') || 'US'}
                </Badge>
                {ex.autonomous_project_id && (
                  <Button asChild variant="ghost" size="sm" className="h-6 px-2 text-xs">
                    <Link to={`/autonomous-research/projects/${ex.autonomous_project_id}`}>
                      Open Parent Project
                    </Link>
                  </Button>
                )}
              </div>
              <CardTitle className="text-base sm:text-lg">{ex.objective}</CardTitle>
              <CardDescription className="font-mono text-[11px]">
                Execution {ex.id} · Stage: {ex.current_node || '-'} · Progress:{' '}
                {ex.progress_percent}%
              </CardDescription>
            </div>

            {!isViewer && gov && (
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {gov.can_pause && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={controls.pause.isPending}
                    onClick={() => void controls.pause.mutateAsync('Paused from workspace header')}
                  >
                    <PauseCircle className="h-3.5 w-3.5" aria-hidden="true" />
                    Pause
                  </Button>
                )}
                {gov.can_resume && (
                  <Button
                    type="button"
                    size="sm"
                    disabled={controls.resume.isPending}
                    onClick={() =>
                      void controls.resume.mutateAsync({
                        approval_id: gov.latest_approval?.id,
                        reason: 'Resumed safely from workspace',
                      })
                    }
                  >
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    Resume
                  </Button>
                )}
                {gov.can_cancel && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={controls.cancel.isPending}
                    onClick={() => void controls.cancel.mutateAsync('Cancelled by user')}
                  >
                    <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                    Cancel
                  </Button>
                )}
              </div>
            )}
          </div>
        </CardHeader>
        <CardContent className="border-t border-border pt-3">
          <nav className="flex flex-wrap gap-1.5" aria-label="Execution workspace views">
            {navTabs.map((tab) => {
              const Icon = tab.icon
              return (
                <NavLink
                  key={tab.to}
                  to={tab.to}
                  end={tab.end}
                  className={({ isActive }) =>
                    cn(
                      'inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors',
                      isActive
                        ? 'border-blue-500/40 bg-blue-500/15 text-blue-200'
                        : 'border-border bg-[#0b1220] text-slate-400 hover:text-slate-100',
                    )
                  }
                >
                  <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>{tab.label}</span>
                </NavLink>
              )
            })}
          </nav>
        </CardContent>
      </Card>

      {(controls.pause.isError || controls.resume.isError || controls.cancel.isError) && (
        <ErrorBanner
          title="Execution control blocked"
          message={
            controls.pause.error?.message ||
            controls.resume.error?.message ||
            controls.cancel.error?.message ||
            'Control action failed'
          }
        />
      )}

      <Outlet />
    </div>
  )
}

export function ExecutionOverviewPlanTab() {
  const { id } = useParams<{ id: string }>()
  const { activeOrganization } = useAuth()
  const isViewer = activeOrganization?.role === 'viewer'
  const detailQuery = useAutonomousExecutionDetail(id)
  const approvePlanMut = useApproveExecutionPlan()

  if (detailQuery.isLoading) return <LoadingState label="Loading execution plan..." />
  if (detailQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load execution plan"
        message={detailQuery.error.message}
        onRetry={() => void detailQuery.refetch()}
      />
    )
  }

  const ex = detailQuery.data!
  const plan = ex.plan

  return (
    <div className="space-y-4">
      {!plan ? (
        <Card>
          <CardContent className="p-6 text-sm text-slate-400">
            No ResearchExecutionPlan record is bound to this execution yet. Plans are persisted once
            the Research Planner Agent initializes.
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle className="text-base">
                  Research Execution Plan (v{plan.version})
                </CardTitle>
                <CardDescription className="font-mono text-xs">
                  Plan Hash: {plan.plan_hash}
                </CardDescription>
              </div>
              <div className="flex items-center gap-2">
                <PlanApprovalBadge status={plan.approval_status} />
                {!isViewer && plan.approval_status === 'pending' && (
                  <Button
                    type="button"
                    size="sm"
                    disabled={approvePlanMut.isPending}
                    onClick={() =>
                      void approvePlanMut.mutateAsync({
                        planId: plan.id,
                        reason: 'Approved from Execution Overview',
                      })
                    }
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Approve Plan
                  </Button>
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-4 text-xs text-slate-300">
            <div>
              <p className="font-medium text-slate-200">Interpreted Objective</p>
              <p className="mt-1 text-slate-300">{plan.interpreted_objective}</p>
            </div>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="rounded-md border border-border bg-[#0b1220] p-3 space-y-2">
                <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                  Selected Agents & Required Evidence
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {plan.selected_agents.map((ag) => (
                    <Badge key={ag} variant="default">
                      {ag}
                    </Badge>
                  ))}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {plan.required_evidence_types.map((ev) => (
                    <Badge key={ev} variant="muted">
                      {ev}
                    </Badge>
                  ))}
                </div>
              </div>

              <div className="rounded-md border border-border bg-[#0b1220] p-3 space-y-2">
                <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                  Authorized Sources & Questions
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {plan.selected_sources.map((src) => (
                    <Badge key={src} variant="success">
                      {src}
                    </Badge>
                  ))}
                </div>
                <ul className="list-disc pl-4 space-y-1 text-slate-300">
                  {plan.research_questions.map((q) => (
                    <li key={q}>{q}</li>
                  ))}
                </ul>
              </div>
            </div>

            {plan.missing_information.length > 0 && (
              <div className="rounded-md border border-amber-500/30 bg-amber-950/20 p-3 text-amber-200">
                <p className="font-medium">Missing Prerequisites & Disclosures</p>
                <ul className="mt-1 list-disc pl-4 space-y-1">
                  {plan.missing_information.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
