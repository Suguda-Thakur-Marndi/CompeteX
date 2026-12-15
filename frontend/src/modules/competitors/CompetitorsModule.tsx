import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BarChart3, Compass, ExternalLink, Search } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { QAStatusBadge } from '@/components/StatusBadge'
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useCompetitorBenchmarks } from '@/hooks/useAnalytics'
import { useOrgCompetitors } from '@/hooks/useAgentResearch'
import { useAuth } from '@/hooks/useAuth'
import { useMarkets } from '@/hooks/useMarkets'

export function CompetitorsModule() {
  const { activeOrganization } = useAuth()
  const marketsQuery = useMarkets()
  const competitorsQuery = useOrgCompetitors(activeOrganization?.id)
  const [selectedMarketId, setSelectedMarketId] = useState<string>('all')
  const [query, setQuery] = useState('')

  const markets = marketsQuery.data ?? []
  const selectedMarket = markets.find((m) => m.id === selectedMarketId)
  const benchmarksQuery = useCompetitorBenchmarks({
    organizationId: activeOrganization?.id,
    countryCode: selectedMarket?.country_code,
  })

  if (competitorsQuery.isLoading) {
    return <LoadingState label="Loading discovered competitors..." />
  }

  if (competitorsQuery.isError) {
    return (
      <ErrorBanner
        message={competitorsQuery.error?.message || 'Unable to load discovered competitors'}
        onRetry={() => void competitorsQuery.refetch()}
      />
    )
  }

  const competitors = competitorsQuery.data ?? []
  const benchmarks = Array.isArray(benchmarksQuery.data?.benchmarks)
    ? benchmarksQuery.data.benchmarks
    : []

  const filtered = competitors.filter((comp) => {
    const matchesMarket = selectedMarketId === 'all' || comp.market_id === selectedMarketId
    const q = query.trim().toLowerCase()
    const matchesQuery =
      !q ||
      comp.name.toLowerCase().includes(q) ||
      (comp.domain ?? '').toLowerCase().includes(q)
    return matchesMarket && matchesQuery
  })

  const filteredBenchmarks = benchmarks.filter((b) => {
    const q = query.trim().toLowerCase()
    return (
      !q ||
      b.competitor_name.toLowerCase().includes(q) ||
      (b.domain ?? '').toLowerCase().includes(q)
    )
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-center">
        <div className="relative w-full md:max-w-xs">
          <Search
            className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500"
            aria-hidden="true"
          />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search competitors or domains..."
            aria-label="Search competitors"
            className="pl-9"
          />
        </div>

        <Select value={selectedMarketId} onValueChange={setSelectedMarketId}>
          <SelectTrigger className="w-full md:w-48" aria-label="Filter by market">
            <SelectValue placeholder="All markets" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Markets</SelectItem>
            {markets.map((market) => (
              <SelectItem key={market.id} value={market.id}>
                {market.code} — {market.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {filteredBenchmarks.length > 0 && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-blue-400" aria-hidden="true" />
              <CardTitle>Side-by-Side Competitor Benchmarks</CardTitle>
            </div>
            <CardDescription>
              Catalog breadth, variants, spec completeness, availability, ratings, and observed
              pricing position (catalog counts never imply revenue or market share)
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Competitor</TableHead>
                  <TableHead>Catalog / Variants</TableHead>
                  <TableHead>Spec Coverage</TableHead>
                  <TableHead>Avg Price / Position</TableHead>
                  <TableHead>Rating</TableHead>
                  <TableHead>In-Stock / Regions</TableHead>
                  <TableHead>Freshness</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredBenchmarks.map((b) => (
                  <TableRow key={b.competitor_id}>
                    <TableCell>
                      <p className="font-medium text-slate-100">{b.competitor_name}</p>
                      <p className="font-mono text-[11px] text-slate-400">
                        {b.domain || b.source_key || '—'}
                      </p>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                      {b.catalog_breadth} SKU(s) · {b.variants_count} var · {b.categories_count} cat
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-300 tabular-nums">
                      {(Number(b.spec_completeness_ratio) * 100).toFixed(0)}%
                    </TableCell>
                    <TableCell className="text-xs">
                      {b.avg_price && b.currency_code ? (
                        <div>
                          <span className="font-mono font-semibold text-blue-300 tabular-nums">
                            {Number(b.avg_price).toFixed(2)} {b.currency_code}
                          </span>
                          {b.price_position_label && (
                            <p className="text-[11px] text-slate-400">{b.price_position_label}</p>
                          )}
                        </div>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                      {b.avg_rating ? `${b.avg_rating} (${b.rating_count})` : '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {b.availability_rate !== null
                        ? `${(Number(b.availability_rate) * 100).toFixed(0)}%`
                        : '—'}{' '}
                      · {b.countries_covered.join(', ') || '—'}
                    </TableCell>
                    <TableCell>
                      <Badge variant={b.data_freshness === 'fresh' ? 'success' : 'warning'}>
                        {b.data_freshness}
                      </Badge>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Attributed Competitor Records</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {filtered.length === 0 ? (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Brand / Competitor</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Primary Domain</TableHead>
                    <TableHead>Confidence</TableHead>
                    <TableHead>QA Status</TableHead>
                    <TableHead>Evidence</TableHead>
                  </TableRow>
                </TableHeader>
              </Table>
              <div className="p-5">
                <EmptyState
                  icon={Compass}
                  badge="Awaiting Discovery"
                  title="No competitor records have been collected yet"
                  description="Launch an autonomous research run in the Research Workspace to discover evidence-backed competing brands and stores."
                  action={
                    <Button asChild size="sm">
                      <Link to="/research">Open Research Workspace</Link>
                    </Button>
                  }
                />
              </div>
            </>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Brand / Competitor</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Primary Domain</TableHead>
                  <TableHead>Confidence</TableHead>
                  <TableHead>QA Status</TableHead>
                  <TableHead>Evidence</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filtered.map((comp) => (
                  <TableRow key={comp.id}>
                    <TableCell>
                      <p className="font-medium text-slate-100">{comp.name}</p>
                      {comp.categories.length > 0 && (
                        <p className="text-xs text-slate-400">
                          {comp.categories.slice(0, 3).join(' · ')}
                        </p>
                      )}
                    </TableCell>
                    <TableCell>
                      <Badge variant="muted">{comp.competitor_type}</Badge>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {comp.domain || comp.website_url || '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                      {(Number(comp.confidence_score) * 100).toFixed(0)}%
                    </TableCell>
                    <TableCell>
                      <QAStatusBadge status={comp.qa_status} />
                    </TableCell>
                    <TableCell>
                      <a
                        href={comp.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-blue-400 hover:text-blue-300"
                      >
                        Source
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {benchmarksQuery.data?.methodology && (
        <p className="text-[11px] text-slate-500">Methodology: {benchmarksQuery.data.methodology}</p>
      )}
    </div>
  )
}
