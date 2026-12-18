import { Globe, Layers, Package, ShieldAlert } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { StatCard } from '@/components/StatCard'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/hooks/useAuth'
import { useGlobalCoverage } from '@/hooks/useConnectors'
import { formatTimestamp } from '@/lib/utils'
import { AvailabilityStateBadge } from '@/modules/connectors/LifecycleBadge'

export function DataCoverageModule() {
  const { activeOrganization } = useAuth()
  const orgId = activeOrganization?.id
  const query = useGlobalCoverage(orgId)

  if (query.isLoading) {
    return <LoadingState label="Computing global market & connector coverage intelligence..." />
  }

  if (query.error) {
    return (
      <ErrorBanner
        title="Unable to compute coverage telemetry"
        message={query.error instanceof Error ? query.error.message : 'Unexpected backend error.'}
        onRetry={() => void query.refetch()}
      />
    )
  }

  const data = query.data
  if (!data) {
    return (
      <EmptyState
        icon={Globe}
        title="No coverage data available"
        description="Configure permitted sources and execute collections to populate market and provider coverage."
      />
    )
  }

  const s = data.summary

  return (
    <div className="min-w-0 space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Products Covered"
          value={s.products_count}
          hint={`${s.prices_count} price observations`}
          icon={Package}
        />
        <StatCard
          label="Active Markets"
          value={data.markets.filter((m) => m.product_count > 0).length}
          hint={`of ${data.markets.length} configured markets`}
          icon={Globe}
        />
        <StatCard
          label="Trust Composite"
          value={`${(s.trust_score * 100).toFixed(0)}%`}
          hint="Weighted methodology transparency"
          icon={Layers}
        />
        <StatCard
          label="Duplicate GTIN / Sync Fail"
          value={`${(s.duplicate_gtin_rate * 100).toFixed(1)}% / ${(s.sync_failure_rate * 100).toFixed(1)}%`}
          hint={`${s.reviews_count} permitted reviews stored`}
          icon={ShieldAlert}
        />
      </div>

      {/* Explicit Availability Banner & Missing-Data Explanations */}
      <Card className="border-slate-700/80 bg-[#0d1524]">
        <CardHeader className="pb-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="text-sm">Coverage Availability & Component Breakdown</CardTitle>
            <AvailabilityStateBadge state={data.global_availability_state} />
          </div>
          <CardDescription className="text-xs text-slate-400">{s.methodology}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          <div className="flex flex-wrap gap-2">
            {Object.entries(s.trust_components).map(([key, val]) => (
              <Badge key={key} variant="muted" className="font-mono">
                {key}: {(val * 100).toFixed(0)}%
              </Badge>
            ))}
          </div>
          {s.missing_data_explanations.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-amber-200/90">
              {s.missing_data_explanations.map((note, idx) => (
                <li key={idx}>{note}</li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Tabs defaultValue="markets" className="space-y-4">
        <TabsList>
          <TabsTrigger value="markets">Markets ({data.markets.length})</TabsTrigger>
          <TabsTrigger value="sources">Providers ({data.sources.length})</TabsTrigger>
          <TabsTrigger value="categories">Categories ({data.categories.length})</TabsTrigger>
          <TabsTrigger value="merchants">Merchants ({data.merchants.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="markets">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Global Market Coverage</CardTitle>
              <CardDescription>
                Measured from actual persisted observations and permitted connector capability per
                market.
              </CardDescription>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Country</TableHead>
                    <TableHead>Currency / Langs / TZ</TableHead>
                    <TableHead>Availability</TableHead>
                    <TableHead>Products</TableHead>
                    <TableHead>Prices</TableHead>
                    <TableHead>Fresh %</TableHead>
                    <TableHead>Notes</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.markets.map((m) => (
                    <TableRow key={m.market_id}>
                      <TableCell className="font-medium text-slate-100">
                        {m.country_code} · {m.country_name}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-300">
                        {m.primary_currency} · [{m.supported_languages.join(', ')}] ·{' '}
                        {m.timezone || 'UTC'}
                      </TableCell>
                      <TableCell>
                        <AvailabilityStateBadge state={m.availability_state} />
                      </TableCell>
                      <TableCell className="font-mono text-xs">{m.product_count}</TableCell>
                      <TableCell className="font-mono text-xs">{m.price_count}</TableCell>
                      <TableCell className="font-mono text-xs">
                        {(m.fresh_ratio * 100).toFixed(0)}%
                      </TableCell>
                      <TableCell className="max-w-xs text-xs text-slate-400">
                        {m.explanations.join(' ') || 'Verified observations available.'}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="sources">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Provider Coverage & Freshness</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Provider</TableHead>
                    <TableHead>Availability</TableHead>
                    <TableHead>Products</TableHead>
                    <TableHead>Prices</TableHead>
                    <TableHead>Reviews</TableHead>
                    <TableHead>Fresh / Stale</TableHead>
                    <TableHead>Last Collected</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.sources.map((src) => (
                    <TableRow key={src.source_id}>
                      <TableCell>
                        <p className="font-medium text-slate-100">{src.name}</p>
                        <p className="font-mono text-[11px] text-slate-400">{src.source_key}</p>
                      </TableCell>
                      <TableCell>
                        <AvailabilityStateBadge state={src.availability_state} />
                      </TableCell>
                      <TableCell className="font-mono text-xs">{src.product_count}</TableCell>
                      <TableCell className="font-mono text-xs">{src.price_count}</TableCell>
                      <TableCell className="font-mono text-xs">{src.review_count}</TableCell>
                      <TableCell className="font-mono text-xs">
                        {src.fresh_count} / {src.stale_count}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-400">
                        {src.last_collected_at ? formatTimestamp(src.last_collected_at) : 'Never'}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="categories">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Product Category Completeness</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Category</TableHead>
                    <TableHead>Products</TableHead>
                    <TableHead>Prices</TableHead>
                    <TableHead>Reviews</TableHead>
                    <TableHead>Identifier Completeness</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.categories.map((c) => (
                    <TableRow key={c.category}>
                      <TableCell className="font-medium text-slate-100">{c.category}</TableCell>
                      <TableCell className="font-mono text-xs">{c.product_count}</TableCell>
                      <TableCell className="font-mono text-xs">{c.price_count}</TableCell>
                      <TableCell className="font-mono text-xs">{c.review_count}</TableCell>
                      <TableCell className="font-mono text-xs">
                        {(c.identifier_completeness * 100).toFixed(0)}%
                      </TableCell>
                    </TableRow>
                  ))}
                  {data.categories.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={5} className="text-center text-xs text-slate-400">
                        No categorized products persisted yet.
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="merchants">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Merchant Catalog Attribution</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Merchant</TableHead>
                    <TableHead>Domain</TableHead>
                    <TableHead>Source Key</TableHead>
                    <TableHead>Products</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.merchants.map((m) => (
                    <TableRow key={m.competitor_id}>
                      <TableCell className="font-medium text-slate-100">{m.name}</TableCell>
                      <TableCell className="font-mono text-xs text-slate-300">
                        {m.domain || '—'}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-400">
                        {m.source_key || '—'}
                      </TableCell>
                      <TableCell className="font-mono text-xs">{m.product_count}</TableCell>
                    </TableRow>
                  ))}
                  {data.merchants.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={4} className="text-center text-xs text-slate-400">
                        No merchants recorded yet.
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
