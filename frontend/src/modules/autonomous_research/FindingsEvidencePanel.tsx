import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { AlertTriangle, Database, ExternalLink, Eye } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useExecutionEvidence, useExecutionFindings } from '@/hooks/useAutonomousResearch'
import {
  ClassificationLegend,
  EvidenceClassificationBadge,
  QaStatusBadge,
} from '@/modules/autonomous_research/AutonomousBadges'
import type { EvidenceClassification, FindingCategory } from '@/types/autonomousResearch'

export function FindingsWorkspacePanel() {
  const { id } = useParams<{ id: string }>()
  const [clsFilter, setClsFilter] = useState<'all' | EvidenceClassification>('all')
  const [catFilter, setCatFilter] = useState<'all' | FindingCategory>('all')

  const findingsQuery = useExecutionFindings({
    executionId: id,
    classification: clsFilter === 'all' ? undefined : clsFilter,
    category: catFilter === 'all' ? undefined : catFilter,
  })

  if (findingsQuery.isLoading) {
    return <LoadingState label="Loading categorized findings & QA provenance..." />
  }
  if (findingsQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load findings"
        message={findingsQuery.error.message}
        onRetry={() => void findingsQuery.refetch()}
      />
    )
  }

  const items = findingsQuery.data?.items ?? []

  return (
    <div className="space-y-4">
      <ClassificationLegend />

      <div className="flex flex-wrap items-center gap-3">
        <div className="w-full sm:w-56">
          <Select
            value={clsFilter}
            onValueChange={(v) => setClsFilter(v as 'all' | EvidenceClassification)}
          >
            <SelectTrigger aria-label="Filter by evidence classification">
              <SelectValue placeholder="All classifications" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Classifications</SelectItem>
              <SelectItem value="OBSERVED_FACT">OBSERVED_FACT</SelectItem>
              <SelectItem value="CALCULATED_RESULT">CALCULATED_RESULT</SelectItem>
              <SelectItem value="ASSUMPTION">ASSUMPTION</SelectItem>
              <SelectItem value="AI_INTERPRETATION">AI_INTERPRETATION</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="w-full sm:w-48">
          <Select
            value={catFilter}
            onValueChange={(v) => setCatFilter(v as 'all' | FindingCategory)}
          >
            <SelectTrigger aria-label="Filter by finding category">
              <SelectValue placeholder="All categories" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Categories</SelectItem>
              <SelectItem value="competitor">Competitor</SelectItem>
              <SelectItem value="product">Product</SelectItem>
              <SelectItem value="pricing">Pricing</SelectItem>
              <SelectItem value="customer">Customer</SelectItem>
              <SelectItem value="market">Market</SelectItem>
              <SelectItem value="decision">Decision</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {items.length === 0 ? (
        <EmptyState
          icon={Eye}
          title="No persisted findings match filters"
          description="Either the workflow has not yet reached domain analysis or no verified findings matched your classification/category filters."
        />
      ) : (
        <div className="space-y-3">
          {items.map((f) => (
            <Card key={f.id}>
              <CardHeader className="pb-3">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <EvidenceClassificationBadge classification={f.classification} />
                      <Badge variant="muted" className="uppercase text-[10px]">
                        {f.finding_category}
                      </Badge>
                      <QaStatusBadge status={f.qa_status} />
                      {f.freshness_status && (
                        <Badge
                          variant={f.freshness_status === 'stale' ? 'warning' : 'muted'}
                          className="text-[10px]"
                        >
                          Freshness: {f.freshness_status}
                        </Badge>
                      )}
                    </div>
                    <CardTitle className="text-base">{f.title}</CardTitle>
                    <CardDescription className="font-mono text-[11px]">
                      Agent: {f.agent_name} · Confidence:{' '}
                      {(Number(f.confidence_score) * 100).toFixed(1)}%
                      {f.market_code ? ` · Market ${f.market_code}` : ''}
                      {f.currency_code ? ` (${f.currency_code})` : ''}
                    </CardDescription>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs text-slate-300">
                <p className="leading-relaxed text-slate-200">{f.claim_text}</p>

                {f.contradicts_finding_id && (
                  <div className="flex items-center gap-2 rounded border border-amber-500/30 bg-amber-950/20 px-3 py-2 text-amber-200">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>
                      Contradiction detected relative to finding{' '}
                      <code className="font-mono">{f.contradicts_finding_id.slice(0, 8)}</code>.
                    </span>
                  </div>
                )}

                {f.qa_notes && (
                  <p className="rounded border border-border/70 bg-[#0b1220] px-3 py-2 text-slate-400">
                    QA Note: {f.qa_notes}
                  </p>
                )}

                {f.evidence_links.length > 0 && (
                  <div className="space-y-1.5 border-t border-border/70 pt-2.5">
                    <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                      Attached Provenance ({f.evidence_links.length})
                    </p>
                    {f.evidence_links.map((lk) => (
                      <div
                        key={lk.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-border/60 bg-[#0b1220] px-2.5 py-1.5 font-mono text-[11px]"
                      >
                        <span className="truncate text-slate-200">
                          {lk.connector_key || lk.source_type}:{' '}
                          {lk.source_url || lk.evidence_excerpt || 'Persisted observation anchor'}
                        </span>
                        <span className="text-slate-400">
                          {lk.observed_at
                            ? `Observed ${new Date(lk.observed_at).toISOString().slice(0, 10)}`
                            : `Collected ${new Date(lk.collected_at).toISOString().slice(0, 10)}`}
                        </span>
                      </div>
                    ))}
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

export function EvidenceExplorerPanel() {
  const { id } = useParams<{ id: string }>()
  const [sourceTypeFilter, setSourceTypeFilter] = useState('')
  const evidenceQuery = useExecutionEvidence({
    executionId: id,
    source_type: sourceTypeFilter || undefined,
  })

  if (evidenceQuery.isLoading) {
    return <LoadingState label="Loading evidence lineage ledger..." />
  }
  if (evidenceQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load evidence provenance"
        message={evidenceQuery.error.message}
        onRetry={() => void evidenceQuery.refetch()}
      />
    )
  }

  const links = evidenceQuery.data?.items ?? []
  const distinctTypes = Array.from(new Set(links.map((l) => l.source_type)))

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-400">
          Every link preserves connector attribution, observation vs. collection timestamps, and
          entity IDs cleanly.
        </p>
        <div className="flex flex-wrap gap-1.5">
          <Button
            type="button"
            size="sm"
            variant={sourceTypeFilter === '' ? 'default' : 'outline'}
            onClick={() => setSourceTypeFilter('')}
          >
            All ({links.length})
          </Button>
          {distinctTypes.map((st) => (
            <Button
              key={st}
              type="button"
              size="sm"
              variant={sourceTypeFilter === st ? 'default' : 'outline'}
              onClick={() => setSourceTypeFilter(st)}
            >
              {st}
            </Button>
          ))}
        </div>
      </div>

      {links.length === 0 ? (
        <EmptyState
          icon={Database}
          title="No evidence links recorded"
          description="No provenance anchors have been persisted for this execution filter."
        />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Evidence Lineage Ledger ({links.length})</CardTitle>
            <CardDescription>Source URLs, entity anchors, markets, and timestamps.</CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Source Type</TableHead>
                  <TableHead>Connector / URL</TableHead>
                  <TableHead>Market / CCY</TableHead>
                  <TableHead>Observed / Collected</TableHead>
                  <TableHead>Linked Entity IDs</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {links.map((lk) => {
                  const anchors = [
                    lk.product_id && `prod:${lk.product_id.slice(0, 6)}`,
                    lk.competitor_id && `comp:${lk.competitor_id.slice(0, 6)}`,
                    lk.price_observation_id && `price:${lk.price_observation_id.slice(0, 6)}`,
                    lk.review_observation_id && `rev:${lk.review_observation_id.slice(0, 6)}`,
                    lk.simulation_run_id && `sim:${lk.simulation_run_id.slice(0, 6)}`,
                    lk.forecast_run_id && `fc:${lk.forecast_run_id.slice(0, 6)}`,
                  ].filter(Boolean)
                  return (
                    <TableRow key={lk.id}>
                      <TableCell>
                        <Badge variant="muted" className="font-mono text-[10px]">
                          {lk.source_type}
                        </Badge>
                      </TableCell>
                      <TableCell className="max-w-xs text-xs">
                        {lk.connector_key && (
                          <span className="block font-mono text-[11px] text-blue-300">
                            {lk.connector_key}
                          </span>
                        )}
                        {lk.source_url && /^https?:\/\//i.test(lk.source_url) ? (
                          <a
                            href={lk.source_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 truncate text-slate-300 hover:underline"
                          >
                            {lk.source_url}
                            <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
                          </a>
                        ) : (
                          <span className="block truncate text-slate-400">
                            {lk.source_url || lk.evidence_excerpt || '-'}
                          </span>
                        )}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-300">
                        {lk.market_code || '-'} / {lk.currency_code || '-'}
                      </TableCell>
                      <TableCell className="font-mono text-[11px] text-slate-400">
                        {lk.observed_at
                          ? `Obs: ${new Date(lk.observed_at).toLocaleDateString()}`
                          : `Col: ${new Date(lk.collected_at).toLocaleDateString()}`}
                      </TableCell>
                      <TableCell className="font-mono text-[11px] text-slate-300">
                        {anchors.join(', ') || '-'}
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
