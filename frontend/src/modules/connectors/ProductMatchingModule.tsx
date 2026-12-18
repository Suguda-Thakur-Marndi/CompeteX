import { useState } from 'react'
import { Check, GitMerge, SearchCheck, X } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { useAuth } from '@/hooks/useAuth'
import {
  useEvaluateProductMatches,
  useProductMatchReviews,
  useReviewProductMatch,
} from '@/hooks/useConnectors'
import { MatchClassificationBadge } from '@/modules/connectors/LifecycleBadge'

export function ProductMatchingModule() {
  const { activeOrganization } = useAuth()
  const orgId = activeOrganization?.id
  const [statusFilter, setStatusFilter] = useState<string | undefined>(undefined)

  const matchesQuery = useProductMatchReviews({
    organizationId: orgId,
    reviewStatus: statusFilter,
  })
  const evalMutation = useEvaluateProductMatches()
  const reviewMutation = useReviewProductMatch()

  if (matchesQuery.isLoading) {
    return <LoadingState label="Loading cross-source product entity candidates..." />
  }

  if (matchesQuery.error) {
    return (
      <ErrorBanner
        title="Unable to load product entity matches"
        message={
          matchesQuery.error instanceof Error ? matchesQuery.error.message : 'Unexpected error.'
        }
        onRetry={() => void matchesQuery.refetch()}
      />
    )
  }

  const matches = matchesQuery.data ?? []

  return (
    <div className="min-w-0 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {[
            { value: undefined, label: 'All Candidates' },
            { value: 'pending_review', label: 'Pending Review' },
            { value: 'approved', label: 'Approved' },
            { value: 'rejected', label: 'Rejected' },
          ].map((opt) => (
            <Button
              key={opt.label}
              type="button"
              size="sm"
              variant={statusFilter === opt.value ? 'default' : 'outline'}
              onClick={() => setStatusFilter(opt.value)}
            >
              {opt.label}
            </Button>
          ))}
        </div>

        <Button
          type="button"
          disabled={evalMutation.isPending || !orgId}
          onClick={() => {
            if (orgId) void evalMutation.mutateAsync({ organizationId: orgId })
          }}
        >
          <SearchCheck className="h-4 w-4" aria-hidden="true" />
          {evalMutation.isPending ? 'Evaluating Catalog...' : 'Evaluate Cross-Source Matches'}
        </Button>
      </div>

      {matches.length === 0 ? (
        <EmptyState
          icon={GitMerge}
          title="No candidate product matches yet"
          description="Collect products across at least two sources or merchants, then click Evaluate Cross-Source Matches to inspect GTIN, SKU, brand, and attribute comparisons."
        />
      ) : (
        <div className="space-y-4">
          {matches.map((m) => (
            <Card key={m.id} className="bg-[#0d1524]">
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <MatchClassificationBadge classification={m.classification} />
                    <Badge
                      variant={
                        m.review_status === 'approved'
                          ? 'success'
                          : m.review_status === 'rejected'
                            ? 'danger'
                            : 'muted'
                      }
                    >
                      {m.review_status}
                    </Badge>
                    <Badge variant="muted" className="font-mono">
                      Confidence {(m.confidence_score * 100).toFixed(1)}%
                    </Badge>
                  </div>
                  <div className="flex gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={reviewMutation.isPending || !orgId}
                      onClick={() => {
                        if (!orgId) return
                        void reviewMutation.mutateAsync({
                          matchId: m.id,
                          organizationId: orgId,
                          reviewStatus: 'approved',
                        })
                      }}
                    >
                      <Check className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                      Approve Match
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={reviewMutation.isPending || !orgId}
                      onClick={() => {
                        if (!orgId) return
                        void reviewMutation.mutateAsync({
                          matchId: m.id,
                          organizationId: orgId,
                          reviewStatus: 'rejected',
                          classification: 'REJECTED',
                        })
                      }}
                    >
                      <X className="h-3.5 w-3.5 text-red-400" aria-hidden="true" />
                      Reject
                    </Button>
                  </div>
                </div>
                <CardDescription className="text-xs text-slate-400">
                  Methodology: <span className="font-mono">{m.methodology}</span>
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid gap-4 md:grid-cols-2">
                  {[
                    { label: 'Primary Entity', p: m.primary_product },
                    { label: 'Candidate Entity', p: m.candidate_product },
                  ].map(({ label, p }) => (
                    <div
                      key={label}
                      className="rounded-md border border-slate-700/70 bg-[#0b1322] p-3 text-xs space-y-1"
                    >
                      <p className="text-[11px] uppercase tracking-wider text-slate-400">{label}</p>
                      <p className="font-semibold text-slate-100">{p?.title || 'Product Record'}</p>
                      <p className="text-slate-300">
                        Brand: <span className="font-mono">{p?.brand || '—'}</span> · GTIN:{' '}
                        <span className="font-mono">{p?.gtin || '—'}</span> · SKU:{' '}
                        <span className="font-mono">{p?.sku || '—'}</span>
                      </p>
                    </div>
                  ))}
                </div>

                {m.matched_identifiers.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="text-slate-400">Matched Evidence:</span>
                    {m.matched_identifiers.map((idStr) => (
                      <Badge key={idStr} variant="success" className="font-mono">
                        {idStr}
                      </Badge>
                    ))}
                  </div>
                )}

                {m.conflicts.length > 0 && (
                  <div className="rounded-md border border-amber-500/40 bg-amber-950/20 p-2.5 text-xs text-amber-200">
                    <p className="font-semibold">Detected Cross-Source Conflicts:</p>
                    <ul className="list-disc pl-4 mt-1">
                      {m.conflicts.map((c, idx) => (
                        <li key={idx}>{c}</li>
                      ))}
                    </ul>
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
