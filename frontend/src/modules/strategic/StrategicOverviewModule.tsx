import { useState } from 'react'
import {
  AlertTriangle,
  Compass,
  DollarSign,
  FileSpreadsheet,
  HelpCircle,
  MessageSquareWarning,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { FxProvenanceDetails } from '@/components/FxProvenanceDetails'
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
import { useMarkets } from '@/hooks/useMarkets'
import {
  useCompetitorStrategies,
  useCustomerNeeds,
  usePricingStrategies,
  useProductPositioning,
  useRefreshStrategy,
  useStrategicOverview,
} from '@/hooks/useStrategicIntelligence'
import { formatTimestamp } from '@/lib/utils'
import type { FeaturePresenceState, StrategyPosture } from '@/types/strategicIntelligence'

const POSTURE_VARIANT: Record<
  StrategyPosture,
  'default' | 'success' | 'warning' | 'danger' | 'muted'
> = {
  maintain_current_pricing: 'success',
  consider_price_reduction: 'warning',
  consider_price_increase: 'default',
  introduce_promotional_campaign: 'default',
  review_regional_pricing: 'warning',
  investigate_high_competitor_price: 'danger',
  investigate_large_discount: 'danger',
}

function TriStateBadge({ state, value }: { state: FeaturePresenceState; value: string | null }) {
  if (state === 'present') {
    return (
      <div className="space-y-0.5">
        <Badge variant="success">Present</Badge>
        {value && <p className="text-[11px] text-slate-300">{value}</p>}
      </div>
    )
  }
  if (state === 'explicitly_absent') {
    return (
      <div className="space-y-0.5">
        <Badge variant="danger">Explicitly Absent</Badge>
        {value && <p className="text-[11px] text-slate-400">{value}</p>}
      </div>
    )
  }
  return (
    <div className="space-y-0.5">
      <Badge variant="muted">Unknown / Not Observed</Badge>
    </div>
  )
}

export function StrategicOverviewModule() {
  const { activeOrganization } = useAuth()
  const marketsQuery = useMarkets()
  const [countryCode, setCountryCode] = useState<string>('all')
  const [targetCurrency, setTargetCurrency] = useState<string>('native')
  const [windowDays, setWindowDays] = useState<string>('30')

  const effCountry = countryCode === 'all' ? undefined : countryCode
  const effCurrency = targetCurrency === 'native' ? undefined : targetCurrency
  const effWindow = Number(windowDays) || 30

  const overviewQuery = useStrategicOverview({
    organizationId: activeOrganization?.id,
    countryCode: effCountry,
    targetCurrency: effCurrency,
    windowDays: effWindow,
  })
  const competitorsQuery = useCompetitorStrategies({
    organizationId: activeOrganization?.id,
    countryCode: effCountry,
    targetCurrency: effCurrency,
    windowDays: effWindow,
  })
  const pricingQuery = usePricingStrategies({
    organizationId: activeOrganization?.id,
    countryCode: effCountry,
    targetCurrency: effCurrency,
    windowDays: effWindow,
  })
  const positioningQuery = useProductPositioning({
    organizationId: activeOrganization?.id,
    countryCode: effCountry,
    targetCurrency: effCurrency,
    windowDays: effWindow,
  })
  const customerNeedsQuery = useCustomerNeeds({
    organizationId: activeOrganization?.id,
    countryCode: effCountry,
  })
  const refreshMutation = useRefreshStrategy()

  if (overviewQuery.isLoading) {
    return <LoadingState label="Computing deterministic strategic intelligence..." />
  }

  if (overviewQuery.isError) {
    return (
      <ErrorBanner
        message={overviewQuery.error?.message || 'Unable to load strategic intelligence'}
        onRetry={() => void overviewQuery.refetch()}
      />
    )
  }

  const overview = overviewQuery.data
  const markets = marketsQuery.data ?? []
  const competitors = competitorsQuery.data?.profiles ?? []
  const pricingStrategies = pricingQuery.data?.strategies ?? []
  const positioningList = positioningQuery.data?.analyses ?? []
  const customerNeeds = customerNeedsQuery.data

  const handleRefresh = () => {
    if (!activeOrganization?.id) return
    refreshMutation.mutate({
      organizationId: activeOrganization.id,
      countryCode: effCountry,
      targetCurrency: effCurrency,
      windowDays: effWindow,
      includeAiInterpretation: true,
    })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-3">
          <Select value={countryCode} onValueChange={setCountryCode}>
            <SelectTrigger className="w-44" aria-label="Filter strategy by market">
              <SelectValue placeholder="All Markets" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Markets</SelectItem>
              {markets.map((m) => (
                <SelectItem key={m.id} value={m.country_code}>
                  {m.country_code} — {m.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={targetCurrency} onValueChange={setTargetCurrency}>
            <SelectTrigger className="w-44" aria-label="Select strategy currency">
              <SelectValue placeholder="Native Currencies" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="native">Native Currencies</SelectItem>
              <SelectItem value="USD">USD (FX Normalized)</SelectItem>
              <SelectItem value="EUR">EUR (FX Normalized)</SelectItem>
              <SelectItem value="GBP">GBP (FX Normalized)</SelectItem>
              <SelectItem value="INR">INR (FX Normalized)</SelectItem>
            </SelectContent>
          </Select>

          <Select value={windowDays} onValueChange={setWindowDays}>
            <SelectTrigger className="w-36" aria-label="Select analysis window">
              <SelectValue placeholder="30 Days" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="7">7 Days</SelectItem>
              <SelectItem value="30">30 Days</SelectItem>
              <SelectItem value="90">90 Days</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <Button
          type="button"
          onClick={handleRefresh}
          disabled={refreshMutation.isPending || !activeOrganization?.id}
        >
          <RefreshCw
            className={`mr-2 h-4 w-4 ${refreshMutation.isPending ? 'animate-spin' : ''}`}
            aria-hidden="true"
          />
          {refreshMutation.isPending ? 'Synthesizing...' : 'Synthesize & Persist'}
        </Button>
      </div>

      {refreshMutation.isError && (
        <ErrorBanner message={refreshMutation.error?.message || 'Strategic synthesis failed'} />
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Evidence Confidence"
          value={
            overview
              ? `${Math.round(overview.overall_confidence.score * 100)}% (${overview.overall_confidence.tier})`
              : '—'
          }
          hint="Deterministic sample, match & freshness score"
          icon={ShieldCheck}
        />
        <StatCard
          label="Competitor Profiles"
          value={overview?.counts.competitors_analyzed ?? 0}
          hint="Attributed catalog & match comparisons"
          icon={Compass}
        />
        <StatCard
          label="Pricing Postures"
          value={overview?.counts.pricing_strategies ?? 0}
          hint="Advisory strategies from verified series"
          icon={DollarSign}
        />
        <StatCard
          label="Priority Actions"
          value={overview?.counts.recommendations ?? 0}
          hint={`${overview?.counts.high_or_critical_recommendations ?? 0} high/critical priority`}
          icon={Sparkles}
        />
      </div>

      {overview && (
        <Card>
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="text-base">Strategic Intelligence Summary</CardTitle>
              <div className="flex items-center gap-2">
                <Badge variant={overview.ai_used ? 'default' : 'muted'}>
                  {overview.ai_used
                    ? `Deterministic + ${overview.ai_provider || 'AI'}`
                    : '100% Deterministic Engine'}
                </Badge>
                <span className="font-mono text-[11px] text-slate-400">
                  {formatTimestamp(overview.generated_at)}
                </span>
              </div>
            </div>
            <CardDescription>
              Grounded strictly in verified observations without inferred sales volume or market share.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-sm text-slate-200">
            <p className="leading-relaxed">{overview.executive_summary}</p>
            {overview.limitations.length > 0 && (
              <div className="rounded-md border border-amber-500/20 bg-amber-950/15 p-3 text-xs text-amber-200/90">
                <p className="mb-1 flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                  Analytical Limitations & Scope Caveats
                </p>
                <ul className="list-disc space-y-1 pl-4">
                  {overview.limitations.map((lim, i) => (
                    <li key={i}>{lim}</li>
                  ))}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      <Tabs defaultValue="competitors">
        <TabsList className="flex flex-wrap h-auto">
          <TabsTrigger value="competitors">Competitors ({competitors.length})</TabsTrigger>
          <TabsTrigger value="pricing">Pricing Strategy ({pricingStrategies.length})</TabsTrigger>
          <TabsTrigger value="positioning">Feature Matrix ({positioningList.length})</TabsTrigger>
          <TabsTrigger value="customer-needs">Customer Needs</TabsTrigger>
        </TabsList>

        <TabsContent value="competitors">
          {competitors.length === 0 ? (
            <EmptyState
              icon={Compass}
              badge="No Competitor Profiles"
              title="No attributed competitors observed"
              description="Collect competitor products or run autonomous discovery to synthesize verified strengths and weaknesses."
            />
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              {competitors.map((comp) => (
                <Card key={comp.competitor_id}>
                  <CardHeader className="pb-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <CardTitle className="text-base">{comp.competitor_name}</CardTitle>
                        <CardDescription>
                          {comp.domain || comp.website_url || 'Verified source'} ·{' '}
                          {comp.recent_change_count} recent verified change(s)
                        </CardDescription>
                      </div>
                      <Badge variant={comp.confidence.tier === 'high' ? 'success' : 'warning'}>
                        {Math.round(comp.confidence.score * 100)}% {comp.confidence.tier}
                      </Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4 text-xs">
                    <div>
                      <p className="mb-1.5 font-semibold text-emerald-300">
                        Verified Strengths ({comp.strengths.length})
                      </p>
                      {comp.strengths.length === 0 ? (
                        <p className="text-slate-500">No standout strengths verified yet.</p>
                      ) : (
                        <ul className="space-y-1.5">
                          {comp.strengths.map((s, idx) => (
                            <li
                              key={idx}
                              className="rounded border border-emerald-500/20 bg-emerald-950/15 p-2 text-slate-200"
                            >
                              <p>{s.claim}</p>
                              <p className="mt-0.5 text-[11px] text-slate-400">
                                {s.measured_value} · {s.comparison_context}
                              </p>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    <div>
                      <p className="mb-1.5 font-semibold text-rose-300">
                        Verified Weaknesses ({comp.weaknesses.length})
                      </p>
                      {comp.weaknesses.length === 0 ? (
                        <p className="text-slate-500">No verified competitive weaknesses observed.</p>
                      ) : (
                        <ul className="space-y-1.5">
                          {comp.weaknesses.map((w, idx) => (
                            <li
                              key={idx}
                              className="rounded border border-rose-500/20 bg-rose-950/15 p-2 text-slate-200"
                            >
                              <p>{w.claim}</p>
                              <p className="mt-0.5 text-[11px] text-slate-400">
                                {w.measured_value} · {w.comparison_context}
                              </p>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    {comp.unobserved_indicators.length > 0 && (
                      <div className="rounded border border-slate-700/70 bg-slate-900/50 p-2.5">
                        <p className="mb-1 flex items-center gap-1 font-medium text-slate-300">
                          <HelpCircle className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                          Unobserved Indicators (Excluded from Weakness Scoring)
                        </p>
                        <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-slate-400">
                          {comp.unobserved_indicators.map((u, idx) => (
                            <li key={idx}>
                              <span className="font-mono text-slate-300">{u.dimension}</span>: {u.note}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="pricing">
          {pricingStrategies.length === 0 ? (
            <EmptyState
              icon={DollarSign}
              badge="No Price Observations"
              title="No pricing strategies available"
              description="Collect historical price observations to evaluate volatility, discounts, and positioning postures."
            />
          ) : (
            <Card>
              <CardContent className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Product / Market</TableHead>
                      <TableHead>Posture</TableHead>
                      <TableHead>Observed / Peer Median</TableHead>
                      <TableHead>Reference Band</TableHead>
                      <TableHead>Volatility & Trend</TableHead>
                      <TableHead>Confidence</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {pricingStrategies.map((ps) => (
                      <TableRow key={`${ps.product_id}-${ps.currency_code}`}>
                        <TableCell>
                          <p className="font-medium text-slate-100">{ps.product_title}</p>
                          <p className="text-xs text-slate-400">
                            {ps.competitor_name || 'Unattributed'} ·{' '}
                            {ps.market_country_code || 'Global'}
                          </p>
                        </TableCell>
                        <TableCell>
                          <Badge variant={POSTURE_VARIANT[ps.strategy_type]}>
                            {ps.strategy_type.replaceAll('_', ' ')}
                          </Badge>
                          <p className="mt-1 max-w-xs text-xs text-slate-400">{ps.rationale}</p>
                        </TableCell>
                        <TableCell className="font-mono text-xs tabular-nums">
                          <p>
                            {ps.current_observed_price} {ps.currency_code}
                          </p>
                          {ps.comparison_median_price && (
                            <p className="text-slate-400">
                              Median {ps.comparison_median_price} ({ps.peer_count} peers)
                            </p>
                          )}
                          {ps.fx_source && (
                            <FxProvenanceDetails
                              originalPrice={ps.original_observed_price ?? ps.current_observed_price}
                              originalCurrency={ps.original_currency_code ?? ps.currency_code}
                              convertedPrice={ps.current_observed_price}
                              targetCurrency={ps.currency_code}
                              exchangeRate={ps.exchange_rate_used}
                              exchangeRateDate={ps.exchange_rate_date}
                              exchangeRateTimestamp={ps.exchange_rate_timestamp}
                              fxSource={ps.fx_source}
                              rateType={ps.fx_rate_type}
                              providerKey={ps.fx_provider_key}
                            />
                          )}
                        </TableCell>
                        <TableCell className="text-xs">
                          {ps.suggested_price_low && ps.suggested_price_high ? (
                            <span className="font-mono text-emerald-300">
                              {ps.suggested_price_low}–{ps.suggested_price_high} {ps.currency_code}
                            </span>
                          ) : (
                            <span className="text-slate-400">
                              {ps.target_omitted_reason || 'Omitted'}
                            </span>
                          )}
                        </TableCell>
                        <TableCell className="font-mono text-xs text-slate-300">
                          <p>{ps.volatility_status}</p>
                          {ps.price_trend_percent && <p>Trend: {ps.price_trend_percent}%</p>}
                        </TableCell>
                        <TableCell>
                          <Badge variant={ps.confidence.tier === 'high' ? 'success' : 'muted'}>
                            {Math.round(ps.confidence.score * 100)}%
                          </Badge>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        <TabsContent value="positioning">
          {positioningList.length === 0 ? (
            <EmptyState
              icon={FileSpreadsheet}
              badge="No Comparable Products"
              title="No feature positioning matrices generated"
              description="At least 2 validated or same-category products are required for tri-state comparison."
            />
          ) : (
            <div className="space-y-6">
              {positioningList.map((pos) => (
                <Card key={pos.comparison_key}>
                  <CardHeader>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <CardTitle className="text-base">{pos.title}</CardTitle>
                        <CardDescription>{pos.equivalence_note}</CardDescription>
                      </div>
                      <Badge variant={pos.is_validated_match ? 'success' : 'warning'}>
                        {pos.is_validated_match
                          ? `Validated Match (${Math.round(pos.equivalence_confidence * 100)}%)`
                          : 'Category Fallback (Unmatched)'}
                      </Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Attribute</TableHead>
                          {pos.products.map((prod) => (
                            <TableHead key={prod.product_id}>{prod.title}</TableHead>
                          ))}
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {pos.feature_matrix.map((row) => (
                          <TableRow key={row.attribute_key}>
                            <TableCell className="text-xs font-medium text-slate-200">
                              {row.label}
                            </TableCell>
                            {pos.products.map((prod) => {
                              const cell = row.cells_by_product[prod.product_id]
                              return (
                                <TableCell key={prod.product_id}>
                                  {cell ? (
                                    <TriStateBadge state={cell.state} value={cell.display_value} />
                                  ) : (
                                    <Badge variant="muted">Unknown / Not Observed</Badge>
                                  )}
                                </TableCell>
                              )
                            })}
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="customer-needs">
          {customerNeedsQuery.isLoading ? (
            <LoadingState label="Evaluating verified customer review observations..." />
          ) : !customerNeeds ||
            customerNeeds.availability_status === 'unavailable' ||
            customerNeeds.availability_status === 'insufficient_data' ? (
            <EmptyState
              icon={MessageSquareWarning}
              badge={
                customerNeeds?.availability_status === 'insufficient_data'
                  ? 'Insufficient Review Sample'
                  : 'Reviews Unavailable'
              }
              title={
                customerNeeds?.availability_status === 'insufficient_data'
                  ? 'Insufficient authorized reviews to generalize customer needs'
                  : 'Authorized review data unavailable'
              }
              description={
                customerNeeds?.unavailable_reason ||
                'No authorized customer review data was found. CompeteX AI never fabricates customer reviews.'
              }
            />
          ) : (
            <div className="space-y-4">
              <div className="rounded-md border border-border bg-card p-4 text-xs text-slate-300">
                <p className="font-semibold text-slate-100">Sample Disclosure</p>
                <p className="mt-1 text-slate-400">{customerNeeds.sample_size_limitation}</p>
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                {customerNeeds.needs.map((need) => (
                  <Card key={`${need.need_type}-${need.category}`}>
                    <CardHeader className="pb-2">
                      <div className="flex items-center justify-between gap-2">
                        <CardTitle className="text-base">{need.label}</CardTitle>
                        <Badge
                          variant={
                            need.need_type === 'recurring_complaint'
                              ? 'danger'
                              : need.need_type === 'positive_experience'
                                ? 'success'
                                : 'warning'
                          }
                        >
                          {need.need_type.replaceAll('_', ' ')}
                        </Badge>
                      </div>
                      <CardDescription>
                        Mentions: {need.mention_count} · Complaints: {need.complaint_count} ·
                        Positive: {need.positive_count} · Requests: {need.feature_request_count}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-2 text-xs text-slate-300">
                      {need.sanitized_excerpts.map((ex, idx) => (
                        <p key={idx} className="rounded bg-slate-900/70 p-2 italic text-slate-300">
                          &ldquo;{ex}&rdquo;
                        </p>
                      ))}
                      <p className="text-[11px] text-slate-500">{need.sample_size_limitation}</p>
                    </CardContent>
                  </Card>
                ))}
              </div>
            </div>
          )}
        </TabsContent>
      </Tabs>
    </div>
  )
}
