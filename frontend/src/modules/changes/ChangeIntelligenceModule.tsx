import { useState } from 'react'
import { ExternalLink, GitCommitHorizontal } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { FxProvenanceDetails } from '@/components/FxProvenanceDetails'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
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
import { useOrgCompetitors } from '@/hooks/useAgentResearch'
import { useAuth } from '@/hooks/useAuth'
import { useProducts } from '@/hooks/useCollections'
import { useMarkets } from '@/hooks/useMarkets'
import { useDetectedChanges } from '@/hooks/useMonitoring'
import { formatTimestamp } from '@/lib/utils'

export function ChangeIntelligenceModule() {
  const { activeOrganization } = useAuth()
  const [category, setCategory] = useState('all')
  const [severity, setSeverity] = useState('all')
  const [marketId, setMarketId] = useState('all')
  const [competitorId, setCompetitorId] = useState('all')
  const [productId, setProductId] = useState('all')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  const marketsQuery = useMarkets()
  const competitorsQuery = useOrgCompetitors(activeOrganization?.id)
  const productsQuery = useProducts({ organizationId: activeOrganization?.id })
  const changesQuery = useDetectedChanges({
    organizationId: activeOrganization?.id,
    changeCategory: category === 'all' ? undefined : category,
    severity: severity === 'all' ? undefined : severity,
    marketId: marketId === 'all' ? undefined : marketId,
    competitorId: competitorId === 'all' ? undefined : competitorId,
    productId: productId === 'all' ? undefined : productId,
    dateFrom: dateFrom ? `${dateFrom}T00:00:00Z` : undefined,
    dateTo: dateTo ? `${dateTo}T23:59:59Z` : undefined,
    limit: 100,
  })

  if (changesQuery.isLoading) {
    return <LoadingState label="Loading verified change intelligence..." />
  }

  if (changesQuery.isError) {
    return (
      <ErrorBanner
        message={changesQuery.error?.message || 'Unable to load detected changes'}
        onRetry={() => void changesQuery.refetch()}
      />
    )
  }

  const changes = Array.isArray(changesQuery.data?.changes) ? changesQuery.data.changes : []
  const markets = marketsQuery.data ?? []
  const competitors = competitorsQuery.data ?? []
  const products = productsQuery.data ?? []

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Change Intelligence Filters</CardTitle>
          <CardDescription>
            Filter verified pricing, availability, product, catalog, and data-quality transitions
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Select value={category} onValueChange={setCategory}>
            <SelectTrigger aria-label="Filter changes by category">
              <SelectValue placeholder="All categories" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Categories</SelectItem>
              <SelectItem value="pricing">Pricing Changes</SelectItem>
              <SelectItem value="availability">Availability Changes</SelectItem>
              <SelectItem value="product">Product Metadata</SelectItem>
              <SelectItem value="catalog">Catalog Discoveries</SelectItem>
              <SelectItem value="data_quality">Data Quality</SelectItem>
            </SelectContent>
          </Select>

          <Select value={severity} onValueChange={setSeverity}>
            <SelectTrigger aria-label="Filter changes by severity">
              <SelectValue placeholder="All severities" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Severities</SelectItem>
              <SelectItem value="critical">Critical</SelectItem>
              <SelectItem value="high">High</SelectItem>
              <SelectItem value="medium">Medium</SelectItem>
              <SelectItem value="low">Low</SelectItem>
              <SelectItem value="informational">Informational</SelectItem>
            </SelectContent>
          </Select>

          <Select value={marketId} onValueChange={setMarketId}>
            <SelectTrigger aria-label="Filter changes by market">
              <SelectValue placeholder="All markets" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Markets</SelectItem>
              {markets.map((m) => (
                <SelectItem key={m.id} value={m.id}>
                  {m.code} — {m.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={competitorId} onValueChange={setCompetitorId}>
            <SelectTrigger aria-label="Filter changes by competitor">
              <SelectValue placeholder="All competitors" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Competitors</SelectItem>
              {competitors.map((c) => (
                <SelectItem key={c.id} value={c.competitor_id ?? c.id}>
                  {c.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={productId} onValueChange={setProductId}>
            <SelectTrigger aria-label="Filter changes by product">
              <SelectValue placeholder="All products" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Products</SelectItem>
              {products.map((p) => (
                <SelectItem key={p.id} value={p.id}>
                  {p.title}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Input
            type="date"
            aria-label="Filter changes from date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
          <Input
            type="date"
            aria-label="Filter changes to date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0">
          {changes.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={GitCommitHorizontal}
                badge="Change Detection"
                title="No detected changes match your filters"
                description="Execute a monitoring cycle across two or more timestamped observations to surface deterministic price, availability, catalog, or quality changes."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Category & Type</TableHead>
                  <TableHead>Severity</TableHead>
                  <TableHead>Summary & Provenance</TableHead>
                  <TableHead>Delta</TableHead>
                  <TableHead>Observed / Detected</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {changes.map((ch) => (
                  <TableRow key={ch.id}>
                    <TableCell className="text-xs">
                      <Badge variant="muted">{ch.change_category}</Badge>
                      <p className="mt-1 font-mono text-[11px] text-slate-300">{ch.change_type}</p>
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant={
                          ch.severity === 'critical' || ch.severity === 'high'
                            ? 'danger'
                            : ch.severity === 'medium'
                              ? 'warning'
                              : 'muted'
                        }
                      >
                        {ch.severity}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs">
                      <p className="font-medium text-slate-100">{ch.summary}</p>
                      <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-slate-400">
                        <span>Status: {ch.verification_status}</span>
                        {ch.source_url && (
                          <a
                            href={ch.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-0.5 text-blue-400 hover:underline"
                          >
                            Evidence
                            <ExternalLink className="h-3 w-3" aria-hidden="true" />
                          </a>
                        )}
                      </div>
                      {(ch.fx_source || ch.exchange_rate_used) && (
                        <FxProvenanceDetails
                          originalPrice={
                            ch.previous_value?.price_amount
                              ? String(ch.previous_value.price_amount)
                              : null
                          }
                          originalCurrency={
                            ch.previous_value?.currency_code
                              ? String(ch.previous_value.currency_code)
                              : null
                          }
                          convertedPrice={
                            ch.new_value?.price_amount ? String(ch.new_value.price_amount) : null
                          }
                          targetCurrency={ch.currency_code}
                          exchangeRate={ch.exchange_rate_used}
                          exchangeRateDate={ch.exchange_rate_date}
                          exchangeRateTimestamp={ch.exchange_rate_timestamp}
                          fxSource={ch.fx_source}
                          rateType={ch.fx_rate_type}
                          providerKey={ch.fx_provider_key}
                        />
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-blue-300 tabular-nums">
                      {ch.percentage_diff
                        ? `${ch.percentage_diff}%`
                        : ch.absolute_diff
                          ? `${ch.absolute_diff} ${ch.currency_code ?? ''}`
                          : '—'}
                    </TableCell>
                    <TableCell className="font-mono text-[11px] text-slate-400">
                      {ch.observation_timestamp
                        ? `Obs ${formatTimestamp(ch.observation_timestamp)}`
                        : '—'}
                      <p>Det {formatTimestamp(ch.detected_at)}</p>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
