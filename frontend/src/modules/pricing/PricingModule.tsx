import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDownRight, ArrowUpRight, DollarSign, TrendingUp } from 'lucide-react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState } from '@/components/EmptyState'
import { FxProvenanceDetails } from '@/components/FxProvenanceDetails'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { DataQualityBadge } from '@/components/StatusBadge'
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
import { usePricingAnalytics, usePricingHistory } from '@/hooks/useAnalytics'
import { useAuth } from '@/hooks/useAuth'
import { useProductPrices, useProducts } from '@/hooks/useCollections'
import { useMarkets } from '@/hooks/useMarkets'
import { formatTimestamp } from '@/lib/utils'

export function PricingModule() {
  const { activeOrganization } = useAuth()
  const marketsQuery = useMarkets()
  const productsQuery = useProducts({ organizationId: activeOrganization?.id })

  const [selectedMarketId, setSelectedMarketId] = useState('all')
  const [selectedProductId, setSelectedProductId] = useState<string>('')
  const [targetCurrency, setTargetCurrency] = useState<string>('native')

  const markets = marketsQuery.data ?? []
  const products = productsQuery.data ?? []
  const effectiveProductId = selectedProductId || products[0]?.id || null
  const selectedMarket = markets.find((m) => m.id === selectedMarketId)
  const effectiveCountryCode = selectedMarket?.country_code
  const effectiveTargetCurrency = targetCurrency === 'native' ? undefined : targetCurrency

  const pricesQuery = useProductPrices(
    effectiveProductId,
    selectedMarketId === 'all' ? undefined : selectedMarketId,
  )
  const pricingAnalyticsQuery = usePricingAnalytics({
    organizationId: activeOrganization?.id,
    countryCode: effectiveCountryCode,
    targetCurrency: effectiveTargetCurrency,
  })
  const pricingHistoryQuery = usePricingHistory({
    organizationId: activeOrganization?.id,
    productId: effectiveProductId ?? undefined,
    countryCode: effectiveCountryCode,
    targetCurrency: effectiveTargetCurrency,
  })

  if (productsQuery.isLoading) {
    return <LoadingState label="Loading price intelligence..." />
  }

  if (productsQuery.isError) {
    return (
      <ErrorBanner
        message={productsQuery.error?.message || 'Unable to load pricing products'}
        onRetry={() => void productsQuery.refetch()}
      />
    )
  }

  const prices = pricesQuery.data ?? []
  const analytics = pricingAnalyticsQuery.data
  const historyData = pricingHistoryQuery.data

  const chartData = [...prices].reverse().map((obs) => ({
    date: obs.observed_at.slice(0, 10),
    price: Number(obs.price_amount),
    currency: obs.currency_code,
    market: obs.market_code ?? '—',
  }))

  const indexChartData = (historyData?.pricing_index ?? []).map((pt) => ({
    date: pt.date,
    index: Number(pt.index_value),
    currency: pt.currency_code,
    constituents: pt.constituents_count,
  }))

  const countryComparison = Array.from(
    prices.reduce((map, obs) => {
      const key = `${obs.market_code ?? 'Unknown'}-${obs.currency_code}`
      if (!map.has(key)) {
        map.set(key, obs)
      }
      return map
    }, new Map<string, (typeof prices)[number]>()),
  ).map(([, obs]) => obs)

  const summaries = analytics?.summaries ?? []
  const competitorDiffs = analytics?.competitor_differences ?? []
  const countryDiffs = analytics?.country_differences ?? []
  const fxQuotes = analytics?.fx_quotes_used ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex flex-wrap items-center gap-3">
          <Select
            value={effectiveProductId ?? 'none'}
            onValueChange={(value) => setSelectedProductId(value === 'none' ? '' : value)}
            disabled={products.length === 0}
          >
            <SelectTrigger className="w-full sm:w-64" aria-label="Select product">
              <SelectValue placeholder="No collected products" />
            </SelectTrigger>
            <SelectContent>
              {products.length === 0 ? (
                <SelectItem value="none">No collected products</SelectItem>
              ) : (
                products.map((product) => (
                  <SelectItem key={product.id} value={product.id}>
                    {product.title}
                  </SelectItem>
                ))
              )}
            </SelectContent>
          </Select>

          <Select value={selectedMarketId} onValueChange={setSelectedMarketId}>
            <SelectTrigger className="w-full sm:w-52" aria-label="Select pricing market">
              <SelectValue placeholder="All markets" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Markets</SelectItem>
              {markets.map((market) => (
                <SelectItem key={market.id} value={market.id}>
                  {market.code} · {market.currency_code} ({market.name})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={targetCurrency} onValueChange={setTargetCurrency}>
            <SelectTrigger className="w-full sm:w-44" aria-label="Target FX currency">
              <SelectValue placeholder="Native currencies" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="native">Native Currencies</SelectItem>
              <SelectItem value="USD">Convert to USD</SelectItem>
              <SelectItem value="EUR">Convert to EUR</SelectItem>
              <SelectItem value="GBP">Convert to GBP</SelectItem>
              <SelectItem value="INR">Convert to INR</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <Button asChild variant="outline" size="sm">
          <Link to="/markets">Manage Market Currencies</Link>
        </Button>
      </div>

      {fxQuotes.length > 0 && (
        <div className="space-y-2 rounded-md border border-border bg-[#0d1524] px-4 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-300">FX Data Source &amp; Reference Rates:</span>
            {fxQuotes.map((q, idx) => (
              <div key={idx} className="inline-flex flex-col">
                <Badge
                  variant={q.is_available ? 'success' : 'warning'}
                  title={
                    q.is_available && q.rate
                      ? `Reference Exchange Rate: ${q.rate} | Exchange Rate Date: ${q.observation_date ?? q.rate_timestamp?.slice(0, 10) ?? '—'} | FX Data Source: ${q.fx_source ?? 'FX'}`
                      : (q.unavailable_reason ?? 'FX quote unavailable')
                  }
                >
                  {q.from_currency} → {q.to_currency}:{' '}
                  {q.is_available && q.rate
                    ? `${Number(q.rate).toFixed(4)} (${q.fx_source ?? 'FX'}${q.observation_date ? ` · ${q.observation_date}` : ''})`
                    : `unavailable (${q.unavailable_reason ?? 'no quote'})`}
                </Badge>
              </div>
            ))}
          </div>
          {fxQuotes.map((q, idx) => (
            <FxProvenanceDetails
              key={`fx-detail-${idx}`}
              originalCurrency={q.from_currency}
              targetCurrency={q.to_currency}
              exchangeRate={q.rate}
              exchangeRateDate={q.observation_date}
              exchangeRateTimestamp={q.rate_timestamp}
              fxSource={q.fx_source}
              rateType={q.rate_type}
              providerKey={q.provider_key}
              unavailableReason={q.unavailable_reason}
              compactLabel={`${q.from_currency} → ${q.to_currency} provenance`}
            />
          ))}
        </div>
      )}

      {countryComparison.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {countryComparison.map((obs) => (
            <Card key={obs.id}>
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs text-slate-400">
                    {obs.market_code ?? 'Market'}
                  </span>
                  <Badge variant="default">{obs.currency_code}</Badge>
                </div>
                <p className="mt-2 font-mono text-xl font-semibold text-slate-100 tabular-nums">
                  {Number(obs.price_amount).toFixed(2)} {obs.currency_code}
                </p>
                <p className="mt-1 text-[11px] text-slate-400">
                  Observed {formatTimestamp(obs.observed_at)}
                </p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Historical Price Trajectory</CardTitle>
            <CardDescription>
              Append-only price observations preserving original source currency without fabricated FX
              rates
            </CardDescription>
          </CardHeader>
          <CardContent>
            {prices.length === 0 ? (
              <EmptyState
                icon={TrendingUp}
                badge="No Telemetry"
                title="Price history series has not been collected yet"
                description="Run a collection job in the Research Workspace to record historical and current regional price observations."
              />
            ) : (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData} margin={{ top: 8, right: 16, left: -12, bottom: 0 }}>
                    <CartesianGrid stroke="#1f2d45" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="date" stroke="#94a3b8" fontSize={12} tickLine={false} />
                    <YAxis stroke="#94a3b8" fontSize={12} tickLine={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #1f2d45',
                        borderRadius: '6px',
                        color: '#f1f5f9',
                        fontSize: '12px',
                      }}
                    />
                    <Line
                      type="monotone"
                      dataKey="price"
                      stroke="#3b82f6"
                      strokeWidth={2}
                      dot={{ r: 3, fill: '#3b82f6' }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Historical Pricing Index (Base = 100)</CardTitle>
            <CardDescription>
              Equal-weight basket movement index across products with verified non-zero baselines
            </CardDescription>
          </CardHeader>
          <CardContent>
            {indexChartData.length === 0 ? (
              <EmptyState
                icon={TrendingUp}
                badge="Index Pending"
                title="Insufficient multi-point series for index"
                description="Collect multiple timestamped price observations to plot the normalized pricing index."
              />
            ) : (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart
                    data={indexChartData}
                    margin={{ top: 8, right: 16, left: -12, bottom: 0 }}
                  >
                    <CartesianGrid stroke="#1f2d45" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="date" stroke="#94a3b8" fontSize={12} tickLine={false} />
                    <YAxis stroke="#94a3b8" fontSize={12} tickLine={false} domain={['auto', 'auto']} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #1f2d45',
                        borderRadius: '6px',
                        color: '#f1f5f9',
                        fontSize: '12px',
                      }}
                    />
                    <Line
                      type="monotone"
                      dataKey="index"
                      name="Basket Index"
                      stroke="#10b981"
                      strokeWidth={2}
                      dot={{ r: 3, fill: '#10b981' }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {summaries.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Competitive Price Positioning Metrics</CardTitle>
            <CardDescription>
              Current, min, median, average, max, range, discount %, and movement computed in
              Decimal ({analytics?.missing_price_products_count ?? 0} product(s) missing prices,{' '}
              {analytics?.zero_price_observations_count ?? 0} zero-price observation(s))
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Product / Competitor</TableHead>
                  <TableHead>Current</TableHead>
                  <TableHead>Min / Median / Max</TableHead>
                  <TableHead>Discount</TableHead>
                  <TableHead>Movement</TableHead>
                  <TableHead>Freshness</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {summaries.map((row) => {
                  const chg = row.price_change_percent ? Number(row.price_change_percent) : null
                  return (
                    <TableRow key={`${row.product_id}-${row.currency_code}`}>
                      <TableCell>
                        <p className="font-medium text-slate-100">{row.product_title}</p>
                        <p className="text-xs text-slate-400">
                          {row.competitor_name || row.brand || 'Unattributed'} ·{' '}
                          {row.country_code || '—'} ({row.observation_count} obs)
                        </p>
                      </TableCell>
                      <TableCell className="font-mono text-xs text-blue-300 tabular-nums">
                        <div>
                          {Number(row.current_price).toFixed(2)} {row.currency_code}
                        </div>
                        {row.converted_current_price &&
                          row.target_currency &&
                          row.currency_code !== row.target_currency && (
                            <p className="text-[11px] text-emerald-300">
                              ≈ {row.converted_display_price ?? Number(row.converted_current_price).toFixed(2)}{' '}
                              {row.target_currency}
                            </p>
                          )}
                        {(row.fx_source || row.fx_unavailable_reason) &&
                          row.target_currency &&
                          row.currency_code !== row.target_currency && (
                            <FxProvenanceDetails
                              originalPrice={Number(row.current_price).toFixed(2)}
                              originalCurrency={row.currency_code}
                              convertedPrice={
                                row.converted_display_price ??
                                (row.converted_current_price
                                  ? Number(row.converted_current_price).toFixed(2)
                                  : null)
                              }
                              targetCurrency={row.target_currency}
                              exchangeRate={row.exchange_rate_used}
                              exchangeRateDate={row.exchange_rate_date}
                              exchangeRateTimestamp={row.exchange_rate_timestamp}
                              fxSource={row.fx_source}
                              rateType={row.fx_rate_type}
                              providerKey={row.fx_provider_key}
                              freshness={row.data_freshness}
                              unavailableReason={row.fx_unavailable_reason}
                            />
                          )}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-300 tabular-nums">
                        {Number(row.lowest_price).toFixed(2)} / {Number(row.median_price).toFixed(2)}{' '}
                        / {Number(row.highest_price).toFixed(2)}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                        {row.discount_percent ? `-${Number(row.discount_percent).toFixed(1)}%` : '—'}
                      </TableCell>
                      <TableCell className="font-mono text-xs tabular-nums">
                        {chg === null ? (
                          <span className="text-slate-500">—</span>
                        ) : chg < 0 ? (
                          <span className="inline-flex items-center gap-0.5 text-emerald-400">
                            <ArrowDownRight className="h-3 w-3" aria-hidden="true" />
                            {chg.toFixed(1)}%
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-0.5 text-amber-300">
                            <ArrowUpRight className="h-3 w-3" aria-hidden="true" />+{chg.toFixed(1)}%
                          </span>
                        )}
                      </TableCell>
                      <TableCell>
                        <Badge variant={row.data_freshness === 'fresh' ? 'success' : 'warning'}>
                          {row.data_freshness}
                        </Badge>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {(competitorDiffs.length > 0 || countryDiffs.length > 0) && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Validated Competitor Price Differences</CardTitle>
              <CardDescription>
                Compared strictly within GTIN/SKU/model-verified ProductMatchResult groups
              </CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Lowest Seller</TableHead>
                    <TableHead>Highest Seller</TableHead>
                    <TableHead>Spread</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {competitorDiffs.map((diff) => (
                    <TableRow key={`${diff.match_group_key}-${diff.currency_code}`}>
                      <TableCell className="text-xs">
                        <p className="font-medium text-emerald-300">
                          {Number(diff.lowest_price).toFixed(2)} {diff.currency_code}
                        </p>
                        <p className="text-slate-400">
                          {diff.lowest_competitor || diff.lowest_product_title}
                        </p>
                      </TableCell>
                      <TableCell className="text-xs">
                        <p className="font-medium text-amber-300">
                          {Number(diff.highest_price).toFixed(2)} {diff.currency_code}
                        </p>
                        <p className="text-slate-400">
                          {diff.highest_competitor || diff.highest_product_title}
                        </p>
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                        {diff.spread_percent ? `${Number(diff.spread_percent).toFixed(1)}%` : diff.spread_amount}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Regional Country Price Spread</CardTitle>
              <CardDescription>
                Cross-country differences over verified matches
              </CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Countries</TableHead>
                    <TableHead>Low → High</TableHead>
                    <TableHead>Spread</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {countryDiffs.map((cd) => (
                    <TableRow key={`${cd.match_group_key}-${cd.currency_code}-country`}>
                      <TableCell className="font-mono text-xs text-slate-200">
                        {cd.countries.join(' vs ')}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-300 tabular-nums">
                        {cd.lowest_country}: {Number(cd.lowest_price).toFixed(2)} →{' '}
                        {cd.highest_country}: {Number(cd.highest_price).toFixed(2)} {cd.currency_code}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-blue-300 tabular-nums">
                        {cd.spread_percent ? `${Number(cd.spread_percent).toFixed(1)}%` : cd.spread_amount}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </div>
      )}

      <Card>
        <CardContent className="p-0">
          {prices.length === 0 ? (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Market</TableHead>
                    <TableHead>Observed Price</TableHead>
                    <TableHead>Original Currency</TableHead>
                    <TableHead>FX Conversion</TableHead>
                    <TableHead>Quality</TableHead>
                    <TableHead>Observed At</TableHead>
                  </TableRow>
                </TableHeader>
              </Table>
              <div className="p-5">
                <EmptyState
                  icon={DollarSign}
                  title="No price observations recorded yet"
                  description="Historical observations appear here once collected products include monetary offers."
                />
              </div>
            </>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Market</TableHead>
                  <TableHead>Price</TableHead>
                  <TableHead>Currency</TableHead>
                  <TableHead>Conversion Status</TableHead>
                  <TableHead>Quality</TableHead>
                  <TableHead>Observed At</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {prices.map((obs) => (
                  <TableRow key={obs.id}>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {obs.market_code ?? '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs font-semibold text-slate-100 tabular-nums">
                      {Number(obs.price_amount).toFixed(2)}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-blue-300">
                      {obs.currency_code}
                    </TableCell>
                    <TableCell>
                      <Badge variant={obs.conversion_status === 'native' ? 'muted' : 'warning'}>
                        {obs.conversion_status}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      <DataQualityBadge status={obs.data_quality_status} />
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                      {formatTimestamp(obs.observed_at)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {analytics?.methodology && (
        <p className="text-[11px] text-slate-500">Methodology: {analytics.methodology}</p>
      )}
    </div>
  )
}
