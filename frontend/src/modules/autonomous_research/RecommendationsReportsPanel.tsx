import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { CheckCircle2, Download, FileText, ListChecks, Sparkles, XCircle } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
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
  useAutonomousReports,
  useCreateAutonomousReport,
  useDecideRecommendation,
  useExecutionRecommendations,
} from '@/hooks/useAutonomousResearch'
import {
  PriorityBadge,
  QaStatusBadge,
  RecommendationApprovalBadge,
} from '@/modules/autonomous_research/AutonomousBadges'
import { autonomousResearchService } from '@/services/autonomousResearchService'
import type { ResearchRecommendation } from '@/types/autonomousResearch'

export function RecommendationsReportsPanel() {
  const { id } = useParams<{ id: string }>()
  const { activeOrganization } = useAuth()
  const isViewer = activeOrganization?.role === 'viewer'

  const recsQuery = useExecutionRecommendations(id)
  const reportsQuery = useAutonomousReports({ executionId: id })
  const decideMut = useDecideRecommendation()
  const createRepMut = useCreateAutonomousReport()

  const [decisionTarget, setDecisionTarget] = useState<{
    rec: ResearchRecommendation
    decision: 'approved' | 'rejected'
  } | null>(null)
  const [reason, setReason] = useState('')
  const [actionError, setActionError] = useState<string | null>(null)
  const [exportingFormat, setExportingFormat] = useState<'json' | 'pdf' | null>(null)

  if (recsQuery.isLoading || reportsQuery.isLoading) {
    return <LoadingState label="Loading recommendations & consolidated executive report..." />
  }
  if (recsQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load recommendations"
        message={recsQuery.error.message}
        onRetry={() => void recsQuery.refetch()}
      />
    )
  }

  const recs = recsQuery.data?.items ?? []
  const reports = reportsQuery.data?.items ?? []
  const report = reports[0]

  async function submitDecision(e: React.FormEvent) {
    e.preventDefault()
    if (!decisionTarget) return
    setActionError(null)
    try {
      await decideMut.mutateAsync({
        recommendationId: decisionTarget.rec.id,
        decision: decisionTarget.decision,
        reason: reason.trim() || undefined,
      })
      setDecisionTarget(null)
      setReason('')
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to save recommendation decision')
      setDecisionTarget(null)
    }
  }

  async function handleGenerateReport() {
    if (!id) return
    setActionError(null)
    try {
      await createRepMut.mutateAsync(id)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to generate report')
    }
  }

  async function handleExport(reportId: string, fmt: 'json' | 'pdf') {
    setActionError(null)
    setExportingFormat(fmt)
    try {
      const blob = await autonomousResearchService.exportReportBlob(reportId, fmt)
      autonomousResearchService.triggerBlobDownload(
        blob,
        `autonomous_report_${reportId.slice(0, 8)}.${fmt}`,
      )
    } catch (err) {
      setActionError(err instanceof Error ? err.message : `Failed to export ${fmt.toUpperCase()}`)
    } finally {
      setExportingFormat(null)
    }
  }

  return (
    <div className="space-y-6">
      {actionError && <ErrorBanner title="Action blocked" message={actionError} />}

      {/* Consolidated Report Section */}
      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <FileText className="h-4 w-4 text-blue-400" aria-hidden="true" />
                {report ? report.title : 'Consolidated Decision Report'}
              </CardTitle>
              <CardDescription>
                {report
                  ? `Generated ${new Date(report.created_at).toLocaleString()} · Facts ${report.fact_count} · Calculated ${report.calculated_count} · Assumptions ${report.assumption_count} · AI Framing ${report.interpretation_count}`
                  : 'Consolidate verified findings, simulations, recommendations, and limitations into JSON/PDF deliverables.'}
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {!report && !isViewer && (
                <Button
                  type="button"
                  size="sm"
                  disabled={createRepMut.isPending}
                  onClick={handleGenerateReport}
                >
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  {createRepMut.isPending ? 'Consolidating...' : 'Generate Report'}
                </Button>
              )}
              {report && (
                <>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={exportingFormat !== null}
                    onClick={() => handleExport(report.id, 'json')}
                  >
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    {exportingFormat === 'json' ? 'Downloading...' : 'Export JSON'}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={exportingFormat !== null}
                    onClick={() => handleExport(report.id, 'pdf')}
                  >
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    {exportingFormat === 'pdf' ? 'Rendering PDF...' : 'Export PDF'}
                  </Button>
                </>
              )}
            </div>
          </div>
        </CardHeader>
        {report && (
          <CardContent className="space-y-4 text-xs text-slate-300">
            <div className="rounded-md border border-border bg-[#0b1220] p-4">
              <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                Executive Summary
              </p>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-100">
                {report.executive_summary}
              </p>
            </div>
            <p className="text-slate-400">
              <strong>Methodology:</strong> {report.methodology}
            </p>
            {report.limitations_json.length > 0 && (
              <div className="rounded-md border border-amber-500/30 bg-amber-950/20 p-3 text-amber-200">
                <p className="font-medium">Limitations & Coverage Gaps</p>
                <ul className="mt-1 list-disc pl-4 space-y-1">
                  {report.limitations_json.map((lim) => (
                    <li key={lim}>{lim}</li>
                  ))}
                </ul>
              </div>
            )}
          </CardContent>
        )}
      </Card>

      {/* Strategic Recommendations Section */}
      {recs.length === 0 ? (
        <EmptyState
          icon={ListChecks}
          title="No strategic recommendations persisted"
          description="No recommendations were generated for this execution (for example, when discovery/pricing-only scope ran without strategic decision modeling)."
        />
      ) : (
        <div className="space-y-4">
          {recs.map((rec) => (
            <Card key={rec.id}>
              <CardHeader>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <PriorityBadge priority={rec.priority} />
                      <RecommendationApprovalBadge status={rec.approval_status} />
                      <QaStatusBadge status={rec.qa_status} />
                      {rec.simulation_run_id && (
                        <Badge variant="default" className="font-mono text-[10px]">
                          Phase 7 Sim {rec.simulation_run_id.slice(0, 8)}
                        </Badge>
                      )}
                      {rec.forecast_run_id && (
                        <Badge variant="success" className="font-mono text-[10px]">
                          Phase 9 Forecast {rec.forecast_run_id.slice(0, 8)}
                        </Badge>
                      )}
                    </div>
                    <CardTitle className="text-base">{rec.title}</CardTitle>
                    <CardDescription className="font-mono text-[11px]">
                      Confidence: {(Number(rec.confidence_score) * 100).toFixed(1)}% · Supporting
                      Findings: {rec.supporting_finding_ids.length}
                    </CardDescription>
                  </div>

                  {!isViewer && (
                    <div className="flex items-center gap-2 shrink-0">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setActionError(null)
                          setDecisionTarget({ rec, decision: 'approved' })
                        }}
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Approve
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setActionError(null)
                          setDecisionTarget({ rec, decision: 'rejected' })
                        }}
                      >
                        <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                        Reject
                      </Button>
                    </div>
                  )}
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs text-slate-300">
                <p className="text-sm text-slate-100">{rec.action_summary}</p>
                <p className="text-slate-300">
                  <strong>Rationale:</strong> {rec.rationale}
                </p>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {rec.expected_tradeoffs.length > 0 && (
                    <div className="rounded border border-border bg-[#0b1220] p-3">
                      <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                        Expected Trade-Offs
                      </p>
                      <ul className="mt-1 list-disc pl-4 space-y-1">
                        {rec.expected_tradeoffs.map((t, i) => (
                          <li key={i}>{String(t)}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {rec.risks.length > 0 && (
                    <div className="rounded border border-border bg-[#0b1220] p-3">
                      <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                        Identified Risks
                      </p>
                      <ul className="mt-1 list-disc pl-4 space-y-1 text-amber-200">
                        {rec.risks.map((r, i) => (
                          <li key={i}>{String(r)}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Confirmation Dialog */}
      <Dialog
        open={Boolean(decisionTarget)}
        onOpenChange={(open) => !open && setDecisionTarget(null)}
      >
        <DialogContent className="w-[calc(100vw-2rem)] sm:w-full">
          <DialogHeader>
            <DialogTitle>
              {decisionTarget?.decision === 'approved'
                ? 'Approve Strategic Recommendation?'
                : 'Reject Strategic Recommendation?'}
            </DialogTitle>
            <DialogDescription>
              Decision is audited cleanly. Recommendations gated by a pending HITL approval must be
              resolved via the Approval Inbox.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={submitDecision} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="rec-decision-reason">Decision Rationale</Label>
              <Input
                id="rec-decision-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Commercial / risk justification..."
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setDecisionTarget(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={decideMut.isPending}>
                {decideMut.isPending ? 'Saving...' : 'Confirm Decision'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
