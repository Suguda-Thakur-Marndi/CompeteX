import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AlertTriangle, Ban, CheckCircle2, Clock, ShieldCheck, XCircle } from 'lucide-react'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/hooks/useAuth'
import {
  useApprovalDecisionActions,
  useApprovalDetail,
  useApprovalHistory,
} from '@/hooks/useAutonomousResearch'
import {
  ApprovalStatusBadge,
  ApprovalTypeBadge,
} from '@/modules/autonomous_research/AutonomousBadges'

export function ApprovalDetailModule() {
  const { approvalId } = useParams<{ approvalId: string }>()
  const { user, activeOrganization } = useAuth()
  const isViewer = activeOrganization?.role === 'viewer'

  const detailQuery = useApprovalDetail(approvalId)
  const historyQuery = useApprovalHistory(approvalId)
  const { decide, cancel } = useApprovalDecisionActions()

  const [renderNowMs] = useState(() => Date.now())
  const [confirmAction, setConfirmAction] = useState<'approved' | 'rejected' | 'cancelled' | null>(
    null,
  )
  const [reason, setReason] = useState('')
  const [autoResume, setAutoResume] = useState(true)
  const [actionError, setActionError] = useState<string | null>(null)

  if (detailQuery.isLoading || historyQuery.isLoading) {
    return <LoadingState label="Loading approval details & immutable audit history..." />
  }
  if (detailQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load approval request"
        message={detailQuery.error.message}
        onRetry={() => void detailQuery.refetch()}
      />
    )
  }

  const app = detailQuery.data!
  const hist = historyQuery.data
  const isPending = app.status === 'pending'
  const isExpired = isPending && new Date(app.expires_at).getTime() <= renderNowMs
  const sodSelfRequested =
    Boolean(app.details_json?.require_separation_of_duties) &&
    app.requested_by_id !== null &&
    user?.id === app.requested_by_id

  const evidenceRefs = Array.isArray(app.details_json?.evidence_references)
    ? (app.details_json.evidence_references as Array<Record<string, unknown>>)
    : []

  async function submitDecision(e: React.FormEvent) {
    e.preventDefault()
    if (!confirmAction) return
    setActionError(null)
    try {
      if (confirmAction === 'cancelled') {
        await cancel.mutateAsync({
          approvalId: app.id,
          reason: reason.trim() || 'Cancelled by operator',
          expectedVersion: app.version,
        })
      } else {
        await decide.mutateAsync({
          approvalId: app.id,
          decision: confirmAction,
          reason: reason.trim() || undefined,
          expectedVersion: app.version,
          autoResume,
        })
      }
      setConfirmAction(null)
      setReason('')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Approval action failed')
      setConfirmAction(null)
    }
  }

  return (
    <div className="space-y-6">
      {actionError && <ErrorBanner title="Decision conflict or policy block" message={actionError} />}

      {isExpired && (
        <Card className="border-red-500/40 bg-red-950/20">
          <CardContent className="flex items-center gap-2 p-4 text-xs text-red-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-red-400" aria-hidden="true" />
            <span>
              This approval passed its expiration deadline ({new Date(app.expires_at).toLocaleString()}
              ) and cannot be approved.
            </span>
          </CardContent>
        </Card>
      )}

      {sodSelfRequested && isPending && (
        <Card className="border-amber-500/40 bg-amber-950/20">
          <CardContent className="flex items-center gap-2 p-4 text-xs text-amber-200">
            <ShieldCheck className="h-4 w-4 shrink-0 text-amber-300" aria-hidden="true" />
            <span>
              Separation-of-Duties policy active: another authorized team member must approve this
              request because you initiated it.
            </span>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <ApprovalTypeBadge approvalType={app.approval_type} />
                <ApprovalStatusBadge status={app.status} />
                <Badge variant="muted" className="font-mono text-[11px]">
                  Optimistic lock v{app.version}
                </Badge>
              </div>
              <CardTitle className="text-lg">{app.summary}</CardTitle>
              <CardDescription className="flex flex-wrap items-center gap-2 font-mono text-xs">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                  Expires {new Date(app.expires_at).toLocaleString()}
                </span>
                {app.execution_id && (
                  <Link
                    to={`/autonomous-research/${app.execution_id}/execution`}
                    className="text-blue-400 hover:underline"
                  >
                    Open Execution {app.execution_id.slice(0, 8)}
                  </Link>
                )}
              </CardDescription>
            </div>

            {!isViewer && isPending && !isExpired && (
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <Button
                  type="button"
                  size="sm"
                  disabled={sodSelfRequested || decide.isPending}
                  onClick={() => {
                    setActionError(null)
                    setConfirmAction('approved')
                  }}
                >
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Approve
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={decide.isPending}
                  onClick={() => {
                    setActionError(null)
                    setConfirmAction('rejected')
                  }}
                >
                  <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                  Reject
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={cancel.isPending}
                  onClick={() => {
                    setActionError(null)
                    setConfirmAction('cancelled')
                  }}
                >
                  <Ban className="h-3.5 w-3.5" aria-hidden="true" />
                  Cancel
                </Button>
              </div>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          {app.decision_reason && (
            <div className="rounded-md border border-border bg-[#0b1220] p-3 text-slate-200">
              <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                Recorded Decision Rationale
              </p>
              <p className="mt-1">{app.decision_reason}</p>
            </div>
          )}

          {/* Sanitized Requested Action & Payload */}
          <div className="rounded-md border border-border bg-[#0b1220] p-3 space-y-2">
            <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
              Redacted Gate Context & Requested Action
            </p>
            <pre className="overflow-x-auto font-mono text-[11px] text-slate-300">
              {JSON.stringify(app.details_json, null, 2)}
            </pre>
          </div>

          {evidenceRefs.length > 0 && (
            <div className="space-y-2">
              <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                Attached Same-Organization Evidence References ({evidenceRefs.length})
              </p>
              {evidenceRefs.map((ref, idx) => (
                <div
                  key={idx}
                  className="rounded border border-border/70 bg-[#0b1220] px-3 py-2 font-mono text-[11px] text-slate-300"
                >
                  {JSON.stringify(ref)}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Decision History & Audit Events */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Immutable Decision Transitions</CardTitle>
            <CardDescription>Versioned state transition ledger.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {(hist?.decision_history ?? app.decision_history).map((entry, idx) => (
              <div
                key={idx}
                className="rounded border border-border/70 bg-[#0b1220] p-2.5 space-y-1"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-medium text-slate-100">
                    v{entry.version}: {entry.from_status || 'new'} &rarr; {entry.to_status}
                  </span>
                  <span className="font-mono text-[10px] text-slate-500">
                    {new Date(entry.timestamp).toLocaleString()}
                  </span>
                </div>
                {entry.reason && <p className="text-slate-300">{entry.reason}</p>}
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Linked Execution Audit Events</CardTitle>
            <CardDescription>Governance timeline emitted around this gate.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {!hist || hist.audit_events.length === 0 ? (
              <p className="text-slate-400">No linked audit events recorded.</p>
            ) : (
              hist.audit_events.map((ev) => (
                <div
                  key={ev.id}
                  className="rounded border border-border/70 bg-[#0b1220] p-2.5 space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Badge variant="muted" className="font-mono text-[10px]">
                      {ev.event_type}
                    </Badge>
                    <span className="font-mono text-[10px] text-slate-500">
                      {new Date(ev.created_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="text-slate-200">{ev.message}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {/* Decision Confirmation Modal */}
      <Dialog open={Boolean(confirmAction)} onOpenChange={(open) => !open && setConfirmAction(null)}>
        <DialogContent className="w-[calc(100vw-2rem)] sm:w-full">
          <DialogHeader>
            <DialogTitle>
              {confirmAction === 'approved'
                ? 'Confirm Approval & Checkpoint Resume'
                : confirmAction === 'rejected'
                  ? 'Confirm Rejection'
                  : 'Cancel Pending Approval'}
            </DialogTitle>
            <DialogDescription>
              This transition uses optimistic version v{app.version} to prevent duplicate or
              conflicting concurrent decisions.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={submitDecision} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="approval-reason">Rationale / Notes</Label>
              <Input
                id="approval-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Document justification for audit log..."
              />
            </div>
            {confirmAction !== 'cancelled' && (
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={autoResume}
                  onChange={(e) => setAutoResume(e.target.checked)}
                />
                Automatically re-enqueue paused workflow checkpoint after persisting decision
              </label>
            )}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setConfirmAction(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={decide.isPending || cancel.isPending}>
                {decide.isPending || cancel.isPending ? 'Submitting...' : 'Confirm'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
