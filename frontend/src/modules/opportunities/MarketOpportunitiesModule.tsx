import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertCircle, ExternalLink, Lightbulb, Sparkles } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { StatCard } from '@/components/StatCard'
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
import { useMarketOpportunities } from '@/hooks/useAnalytics'
import { useAuth } from '@/hooks/useAuth'
import { useMarkets } from '@/hooks/useMarkets'

const TYPE_LABELS: Record<string, string> = {
  repeated_negative_review: 'Customer Complaint Gap',
  missing_product_feature: 'Missing Feature / Spec Gap',
  price_dispersion: 'Price Dispersion Spread',
  availability_gap: 'Competitor Stockout Window',
  regional_catalog_gap: 'Regional Catalog Absence',
}

export function MarketOpportunitiesModule() {
  const { activeOrganization } = useAuth()
  const marketsQuery = useMarkets()
  const [countryFilter, setCountryFilter] = useState<string>('all')
  const [typeFilter, setTypeFilter] = useState<string>('all')

  const opportunitiesQuery = useMarketOpportunities({
    organizationId: activeOrganization?.id,
    countryCode: countryFilter === 'all' ? undefined : countryFilter,
    opportunityType: typeFilter === 'all' ? undefined : typeFilter,
  })

  if (opportunitiesQuery.isLoading) {
    return <LoadingState label="Detecting competitive market opportunities..." />
  }

  if (opportunitiesQuery.isError) {
    return (
      <ErrorBanner
        message={opportunitiesQuery.error?.message || 'Unable to compute market opportunities'}
        onRetry={() => void opportunitiesQuery.refetch()}
      />
    )
  }

  const data = opportunitiesQuery.data
  const opportunities = data?.opportunities ?? []
  const markets = marketsQuery.data ?? []

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label="Detected Signals"
          value={opportunities.length > 0 ? data?.total_count ?? opportunities.length : '—'}
          hint="Deterministic gap detections from verified records"
          icon={Lightbulb}
        />
        <StatCard
          label="High-Confidence Gaps"
          value={
            opportunities.length > 0
              ? opportunities.filter((o) => o.confidence_score >= 0.8).length
              : '—'
          }
          hint="Confidence >= 80% with attributed observations"
          icon={Sparkles}
        />
        <StatCard
          label="Fresh Signals"
          value={
            opportunities.length > 0
              ? opportunities.filter((o) => o.data_freshness === 'fresh').length
              : '—'
          }
          hint="Captured within last 7 days"
          icon={AlertCircle}
        />
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Select value={countryFilter} onValueChange={setCountryFilter}>
          <SelectTrigger className="w-full sm:w-52" aria-label="Filter opportunities by country">
            <SelectValue placeholder="All Countries" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Countries</SelectItem>
            {markets.map((m) => (
              <SelectItem key={m.id} value={m.country_code}>
                {m.country_code} — {m.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select value={typeFilter} onValueChange={setTypeFilter}>
          <SelectTrigger className="w-full sm:w-64" aria-label="Filter opportunities by type">
            <SelectValue placeholder="All Signal Types" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Signal Types</SelectItem>
            {Object.entries(TYPE_LABELS).map(([key, label]) => (
              <SelectItem key={key} value={key}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {Array.isArray(data?.limitations) && data.limitations.length > 0 && (
        <div className="rounded-md border border-amber-500/25 bg-amber-500/5 px-4 py-3 text-xs text-amber-200">
          <p className="font-semibold">Evidence Scope Disclosure</p>
          <p className="mt-1 text-amber-200/80">{data.limitations[0]}</p>
        </div>
      )}

      {opportunities.length === 0 ? (
        <EmptyState
          icon={Lightbulb}
          badge="Awaiting Signal Coverage"
          title="No market opportunities detected yet"
          description="Collect multi-competitor products, matched GTIN/SKU comparisons, or customer reviews to surface deterministic pricing, feature, availability, and regional gaps."
          action={
            <Button asChild size="sm">
              <Link to="/research">Run Research in Workspace</Link>
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {opportunities.map((opp, idx) => (
            <Card key={`${opp.opportunity_type}-${opp.title}-${idx}`}>
              <CardHeader className="pb-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="default">
                        {TYPE_LABELS[opp.opportunity_type] ?? opp.opportunity_type}
                      </Badge>
                      {opp.country_code && <Badge variant="muted">{opp.country_code}</Badge>}
                      <Badge variant={opp.data_freshness === 'fresh' ? 'success' : 'warning'}>
                        {opp.data_freshness}
                      </Badge>
                    </div>
                    <CardTitle className="text-base">{opp.title}</CardTitle>
                  </div>
                  <span className="font-mono text-xs text-emerald-300 tabular-nums">
                    {(opp.confidence_score * 100).toFixed(0)}% conf
                  </span>
                </div>
                <CardDescription className="pt-1 text-slate-300">{opp.description}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                {opp.supporting_observations.length > 0 && (
                  <div>
                    <p className="mb-1 font-semibold text-slate-200">Supporting Observations</p>
                    <ul className="list-disc space-y-1 pl-4 text-slate-300">
                      {opp.supporting_observations.map((obs, oIdx) => (
                        <li key={oIdx}>{obs}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {opp.product_references.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {opp.product_references.map((pr, pIdx) => (
                      <Badge key={pIdx} variant="muted">
                        {pr.title || pr.product_id}
                      </Badge>
                    ))}
                  </div>
                )}

                {opp.limitations.length > 0 && (
                  <p className="text-[11px] text-slate-400">
                    Limitation: {opp.limitations.join(' ')}
                  </p>
                )}

                {opp.evidence_urls.length > 0 && (
                  <div className="flex flex-wrap gap-3 pt-1">
                    {opp.evidence_urls.slice(0, 3).map((url, uIdx) => (
                      <a
                        key={uIdx}
                        href={url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-blue-400 hover:text-blue-300"
                      >
                        Evidence #{uIdx + 1}
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {data?.methodology && (
        <p className="text-[11px] text-slate-500">Methodology: {data.methodology}</p>
      )}
    </div>
  )
}
