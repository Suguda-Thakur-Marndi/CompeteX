import { useState } from 'react'
import { CheckCircle2, ExternalLink, Lightbulb, ShieldCheck, XCircle } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAuth } from '@/hooks/useAuth'
import {
  useRefreshStrategy,
  useStrategicRecommendations,
  useTriageRecommendation,
} from '@/hooks/useStrategicIntelligence'
import type { RecommendationPriority, RecommendationStatus } from '@/types/strategicIntelligence'

const PRIO_VARIANT: Record<
  RecommendationPriority,
  'danger' | 'warning' | 'default' | 'muted'
> = {
  critical: 'danger',
  high: 'warning',
  medium: 'default',
  low: 'muted',
}

const STATUS_VARIANT: Record<RecommendationStatus, 'muted' | 'default' | 'success' | 'warning'> = {
  open: 'default',
  reviewed: 'warning',
  accepted: 'success',
  dismissed: 'muted',
}

export function RecommendationsModule() {
  const { activeOrganization } = useAuth()
  const [category, setCategory] = useState<string>('all')
  const [priority, setPriority] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [notesById, setNotesById] = useState<Record<string, string>>({})

  const recsQuery = useStrategicRecommendations({
    organizationId: activeOrganization?.id,
    category: category === 'all' ? undefined : category,
    priority: priority === 'all' ? undefined : priority,
    status: statusFilter === 'all' ? undefined : statusFilter,
  })
  const triageMutation = useTriageRecommendation()
  const refreshMutation = useRefreshStrategy()

  if (recsQuery.isLoading) {
    return <LoadingState label="Loading prioritized strategic recommendations..." />
  }

  if (recsQuery.isError) {
    return (
      <ErrorBanner
        message={recsQuery.error?.message || 'Unable to load recommendations'}
        onRetry={() => void recsQuery.refetch()}
      />
    )
  }

  const recommendations = recsQuery.data?.recommendations ?? []
  const analysisRunId = recsQuery.data?.analysis_run_id

  const handleTriage = (id: string | null, status: RecommendationStatus) => {
    if (!id) return
    triageMutation.mutate({
      recommendationId: id,
      organizationId: activeOrganization?.id,
      status,
      reviewNote: notesById[id],
    })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-3">
          <Select value={category} onValueChange={setCategory}>
            <SelectTrigger className="w-48" aria-label="Filter by recommendation category">
              <SelectValue placeholder="All Categories" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Categories</SelectItem>
              <SelectItem value="pricing">Pricing</SelectItem>
              <SelectItem value="product_positioning">Product Positioning</SelectItem>
              <SelectItem value="competitor_response">Competitor Response</SelectItem>
              <SelectItem value="customer_experience">Customer Experience</SelectItem>
              <SelectItem value="market_gap">Market Gap</SelectItem>
              <SelectItem value="data_coverage">Data Coverage</SelectItem>
            </SelectContent>
          </Select>

          <Select value={priority} onValueChange={setPriority}>
            <SelectTrigger className="w-40" aria-label="Filter by priority">
              <SelectValue placeholder="All Priorities" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Priorities</SelectItem>
              <SelectItem value="critical">Critical</SelectItem>
              <SelectItem value="high">High</SelectItem>
              <SelectItem value="medium">Medium</SelectItem>
              <SelectItem value="low">Low</SelectItem>
            </SelectContent>
          </Select>

          <Select value={statusFilter} onValueChange={setStatusFilter}>
            <SelectTrigger className="w-40" aria-label="Filter by status">
              <SelectValue placeholder="All Statuses" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Statuses</SelectItem>
              <SelectItem value="open">Open</SelectItem>
              <SelectItem value="reviewed">Reviewed</SelectItem>
              <SelectItem value="accepted">Accepted</SelectItem>
              <SelectItem value="dismissed">Dismissed</SelectItem>
            </SelectContent>
          </Select>
        </div>

        {!analysisRunId && activeOrganization?.id && (
          <Button
            type="button"
            variant="outline"
            onClick={() =>
              refreshMutation.mutate({
                organizationId: activeOrganization.id,
                includeAiInterpretation: true,
              })
            }
            disabled={refreshMutation.isPending}
          >
            Persist Recommendations Snapshot
          </Button>
        )}
      </div>

      {recommendations.length === 0 ? (
        <EmptyState
          icon={Lightbulb}
          badge="No Recommendations"
          title="No strategic recommendations match filters"
          description="Synthesize strategy from verified observations or adjust category/status filters."
        />
      ) : (
        <div className="space-y-4">
          {recommendations.map((rec) => (
            <Card key={rec.id || rec.recommendation_key}>
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="mb-1.5 flex flex-wrap items-center gap-2">
                      <Badge variant={PRIO_VARIANT[rec.priority]}>
                        {rec.priority.toUpperCase()} · {rec.priority_score.toFixed(0)}/100
                      </Badge>
                      <Badge variant="muted">{rec.category.replaceAll('_', ' ')}</Badge>
                      <Badge variant={STATUS_VARIANT[rec.status]}>{rec.status}</Badge>
                    </div>
                    <CardTitle className="text-base">{rec.title}</CardTitle>
                    <CardDescription>{rec.action_type.replaceAll('_', ' ')}</CardDescription>
                  </div>
                  <div className="flex items-center gap-1.5 text-xs text-slate-300">
                    <ShieldCheck className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                    <span className="font-mono">
                      {Math.round(rec.confidence.score * 100)}% ({rec.confidence.tier})
                    </span>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <p className="text-sm text-slate-200 leading-relaxed">{rec.summary}</p>

                {rec.measured_facts.length > 0 && (
                  <div className="rounded border border-border bg-[#0c1320] p-3">
                    <p className="mb-1 font-semibold text-emerald-300">Supporting Facts</p>
                    <ul className="list-disc space-y-1 pl-4 text-slate-300">
                      {rec.measured_facts.map((f, idx) => (
                        <li key={idx}>{f}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {rec.ai_rationale && (
                  <p className="rounded border border-blue-500/20 bg-blue-950/15 p-2.5 text-slate-300">
                    <span className="font-semibold text-blue-300">AI Strategic Context: </span>
                    {rec.ai_rationale}
                  </p>
                )}

                {rec.evidence_refs.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {rec.evidence_refs.slice(0, 4).map((ev, idx) =>
                      ev.source_url ? (
                        <a
                          key={idx}
                          href={ev.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded border border-border px-2 py-1 text-[11px] text-blue-300 hover:bg-slate-800"
                        >
                          {ev.label.slice(0, 48)}
                          <ExternalLink className="h-3 w-3" aria-hidden="true" />
                        </a>
                      ) : (
                        <span
                          key={idx}
                          className="rounded border border-border px-2 py-1 text-[11px] text-slate-400"
                        >
                          {ev.label.slice(0, 48)}
                        </span>
                      ),
                    )}
                  </div>
                )}

                {rec.limitations.length > 0 && (
                  <p className="text-[11px] text-amber-200/80">
                    Limitations: {rec.limitations.join(' ')}
                  </p>
                )}

                {rec.id && (
                  <div className="flex flex-col gap-2 border-t border-border pt-3 sm:flex-row sm:items-center sm:justify-between">
                    <Input
                      placeholder="Optional triage note..."
                      value={notesById[rec.id] ?? rec.review_note ?? ''}
                      onChange={(e) =>
                        setNotesById((prev) => ({ ...prev, [rec.id!]: e.target.value }))
                      }
                      className="sm:max-w-xs h-8 text-xs"
                      aria-label={`Review note for ${rec.title}`}
                    />
                    <div className="flex flex-wrap gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={triageMutation.isPending}
                        onClick={() => handleTriage(rec.id, 'reviewed')}
                      >
                        Mark Reviewed
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={triageMutation.isPending}
                        onClick={() => handleTriage(rec.id, 'accepted')}
                      >
                        <CheckCircle2 className="mr-1 h-3.5 w-3.5 text-emerald-400" />
                        Accept
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={triageMutation.isPending}
                        onClick={() => handleTriage(rec.id, 'dismissed')}
                      >
                        <XCircle className="mr-1 h-3.5 w-3.5 text-slate-400" />
                        Dismiss
                      </Button>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
