import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowRight, Clock, ShieldAlert } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useAuth } from '@/hooks/useAuth'
import { useAutonomousApprovals } from '@/hooks/useAutonomousResearch'
import {
  ApprovalStatusBadge,
  ApprovalTypeBadge,
} from '@/modules/autonomous_research/AutonomousBadges'
import type { ApprovalStatus } from '@/types/autonomousResearch'

export function ApprovalInboxModule({ scopedExecutionId }: { scopedExecutionId?: string }) {
  const { id } = useParams<{ id: string }>()
  const effectiveExecId = scopedExecutionId ?? id
  const { activeOrganizationId } = useAuth()
  const [statusFilter, setStatusFilter] = useState<'all' | ApprovalStatus>('pending')
  const [renderNowMs] = useState(() => Date.now())

  const approvalsQuery = useAutonomousApprovals({
    organizationId: effectiveExecId ? undefined : activeOrganizationId,
    executionId: effectiveExecId,
    status: statusFilter === 'all' ? undefined : statusFilter,
  })

  if (!activeOrganizationId && !effectiveExecId) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="Organization required"
        description="Select an organization to inspect its HITL approval queue."
      />
    )
  }

  if (approvalsQuery.isLoading) {
    return <LoadingState label="Loading Human-in-the-Loop approval inbox..." />
  }
  if (approvalsQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load approvals"
        message={approvalsQuery.error.message}
        onRetry={() => void approvalsQuery.refetch()}
      />
    )
  }

  const items = approvalsQuery.data?.items ?? []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Approval status filter">
        {(['pending', 'approved', 'rejected', 'expired', 'cancelled', 'all'] as const).map((st) => (
          <Button
            key={st}
            type="button"
            size="sm"
            variant={statusFilter === st ? 'default' : 'outline'}
            onClick={() => setStatusFilter(st)}
          >
            {st === 'all' ? 'All' : st.charAt(0).toUpperCase() + st.slice(1)}
          </Button>
        ))}
      </div>

      {items.length === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title={
            statusFilter === 'pending'
              ? 'No pending approvals'
              : `No ${statusFilter} approvals found`
          }
          description="Autonomous workflows pause at this queue whenever policy requires human review of plan scope, budget limits, scope expansion, consequential actions, or recommendations."
        />
      ) : (
        <div className="space-y-3">
          {items.map((app) => {
            const isOverdue =
              app.status === 'pending' && new Date(app.expires_at).getTime() <= renderNowMs
            return (
              <Card key={app.id}>
                <CardHeader>
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <ApprovalTypeBadge approvalType={app.approval_type} />
                        <ApprovalStatusBadge status={app.status} />
                        <Badge variant="muted" className="font-mono text-[10px]">
                          v{app.version}
                        </Badge>
                        {isOverdue && <Badge variant="danger">Expired deadline reached</Badge>}
                      </div>
                      <CardTitle className="text-base">{app.summary}</CardTitle>
                      <CardDescription className="flex items-center gap-1.5 font-mono text-[11px]">
                        <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
                        Expires {new Date(app.expires_at).toLocaleString()} · Subject{' '}
                        {app.subject_type}
                      </CardDescription>
                    </div>
                    <Button asChild size="sm" className="shrink-0">
                      <Link to={`/autonomous-research/approvals/${app.id}`}>
                        Inspect & Decide
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </Link>
                    </Button>
                  </div>
                </CardHeader>
                {app.decision_reason && (
                  <CardContent className="pt-0 text-xs text-slate-300">
                    <strong>Decision Rationale:</strong> {app.decision_reason}
                  </CardContent>
                )}
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}
