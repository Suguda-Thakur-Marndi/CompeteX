import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertCircle, ArrowRight, LineChart, Play, ShieldCheck } from 'lucide-react'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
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
import { useAuth } from '@/hooks/useAuth'
import { useProducts } from '@/hooks/useCollections'
import {
  useCreateForecast,
  useForecastModels,
  useForecastRuns,
  useProductForecastEligibility,
} from '@/hooks/useForecasting'
import { formatTimestamp } from '@/lib/utils'
import {
  ConfidenceTierBadge,
  EligibilityBadge,
} from '@/modules/forecasting/ForecastBadges'
import { forecastingService } from '@/services/forecastingService'
import type { ForecastRun } from '@/types/forecasting'

interface ChartRow {
  date: string
  historicalPrice: number | null
  predictedPrice: number | null
  intervalBand: [number, number] | null
  lowerBound: number | null
  upperBound: number | null
}

function buildChartData(run: ForecastRun | undefined): {
  rows: ChartRow[]
  cutoffDate: string | undefined
} {
  if (!run) return { rows: [], cutoffDate: undefined }
  const rows: ChartRow[] = run.historical_series_snapshot.map((h) => ({
    date: h.obs_date,
    historicalPrice: Number(h.price),
    predictedPrice: null,
    intervalBand: null,
    lowerBound: null,
    upperBound: null,
  }))
  const cutoffDate = rows.length > 0 ? rows[rows.length - 1].date : undefined
  for (const p of run.predictions) {
    const lo = p.lower_bound !== null ? Number(p.lower_bound) : null
    const hi = p.upper_bound !== null ? Number(p.upper_bound) : null
    rows.push({
      date: p.target_date,
      historicalPrice: null,
      predictedPrice: Number(p.predicted_price),
      intervalBand: lo !== null && hi !== null ? [lo, hi] : null,
      lowerBound: lo,
      upperBound: hi,
    })
  }
  return { rows, cutoffDate }
}

export function PriceForecastingModule() {
  const { activeOrganization } = useAuth()
  const navigate = useNavigate()
  const productsQuery = useProducts({ organizationId: activeOrganization?.id })
  const modelsQuery = useForecastModels(activeOrganization?.id)
  const createForecast = useCreateForecast()

  const [selectedProductId, setSelectedProductId] = useState<string>('')
  const [horizonDays, setHorizonDays] = useState<string>('7')
  const [modelKey, setModelKey] = useState<string>('auto')
  const [targetCurrency, setTargetCurrency] = useState<string>('native')
  const [seedNotice, setSeedNotice] = useState<string | null>(null)

  const products = productsQuery.data ?? []
  const effectiveProductId = selectedProductId || products[0]?.id || undefined
  const effCurrency = targetCurrency === 'native' ? undefined : targetCurrency

  const eligQuery = useProductForecastEligibility(
    effectiveProductId,
    activeOrganization?.id,
    effCurrency,
  )
  const runsQuery = useForecastRuns(activeOrganization?.id, effectiveProductId)

  if (productsQuery.isLoading) {
    return <LoadingState label="Loading product catalog for forecasting..." />
  }
  if (productsQuery.isError) {
    return (
      <ErrorBanner
        message={productsQuery.error?.message || 'Failed to load products'}
        onRetry={() => void productsQuery.refetch()}
      />
    )
  }
  if (products.length === 0) {
    return (
      <EmptyState
        icon={LineChart}
        title="No products available"
        description="Collect product pricing histories before inspecting forecasting readiness."
      />
    )
  }

  const latestRun = runsQuery.data?.[0]
  const { rows: chartRows, cutoffDate } = buildChartData(latestRun)
  const elig = eligQuery.data

  const handleRun = () => {
    if (!activeOrganization?.id || !effectiveProductId) return
    setSeedNotice(null)
    createForecast.mutate({
      organization_id: activeOrganization.id,
      product_id: effectiveProductId,
      horizon_days: Number(horizonDays),
      model_key: modelKey === 'auto' ? undefined : modelKey,
      target_currency: effCurrency ?? null,
      fx_fallback_policy: 'strict',
    })
  }

  const handleSeedSimulation = async (runId: string) => {
    if (!activeOrganization?.id) return
    try {
      const seed = await forecastingService.buildSimulationSeed(runId, activeOrganization.id)
      setSeedNotice(
        `Seeded assumption proposed_price=${String(seed.proposed_price)} (${String(seed.target_currency)}). Navigating to Strategy Simulation...`,
      )
      navigate('/simulations', { state: { forecastSeed: seed } })
    } catch (err) {
      setSeedNotice(err instanceof Error ? err.message : 'Unable to prepare simulation seed')
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Forecast Configuration & Sufficiency Check</CardTitle>
          <CardDescription>
            Cutoff-strict deterministic forecasting; sparse products are honestly refused.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 md:grid-cols-5">
          <div className="md:col-span-2">
            <p className="mb-1.5 text-xs text-slate-400">Product</p>
            <Select value={effectiveProductId ?? ''} onValueChange={setSelectedProductId}>
              <SelectTrigger aria-label="Select product">
                <SelectValue placeholder="Choose product" />
              </SelectTrigger>
              <SelectContent>
                {products.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.title}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div>
            <p className="mb-1.5 text-xs text-slate-400">Horizon</p>
            <Select value={horizonDays} onValueChange={setHorizonDays}>
              <SelectTrigger aria-label="Select forecast horizon">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {['7', '14', '30', '60', '90'].map((h) => (
                  <SelectItem key={h} value={h}>
                    {h} days
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div>
            <p className="mb-1.5 text-xs text-slate-400">Model</p>
            <Select value={modelKey} onValueChange={setModelKey}>
              <SelectTrigger aria-label="Select forecasting model">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="auto">Auto (Backtest Winner)</SelectItem>
                {(modelsQuery.data ?? []).map((m) => (
                  <SelectItem key={m.model_key} value={m.model_key}>
                    {m.model_key}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div>
            <p className="mb-1.5 text-xs text-slate-400">Currency</p>
            <Select value={targetCurrency} onValueChange={setTargetCurrency}>
              <SelectTrigger aria-label="Select currency">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="native">Native Observed</SelectItem>
                <SelectItem value="USD">USD</SelectItem>
                <SelectItem value="EUR">EUR</SelectItem>
                <SelectItem value="GBP">GBP</SelectItem>
                <SelectItem value="INR">INR</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="md:col-span-5 flex flex-wrap items-center justify-between gap-3 pt-1">
            {elig && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-300">
                <EligibilityBadge status={elig.overall_status} />
                <span>
                  {elig.distinct_days} distinct day(s) ({elig.span_days}d span, {elig.observation_count} valid obs)
                </span>
                <Badge variant="default">{elig.currency_code}</Badge>
                <Badge variant="muted">Freshness: {elig.data_freshness}</Badge>
              </div>
            )}
            <Button onClick={handleRun} disabled={createForecast.isPending} size="sm">
              <Play className="mr-1.5 h-3.5 w-3.5" />
              {createForecast.isPending ? 'Evaluating...' : 'Run Forecast'}
            </Button>
          </div>
        </CardContent>
      </Card>

      {elig && elig.overall_status !== 'ELIGIBLE' && (
        <div className="flex items-start gap-3 rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-100">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <div className="space-y-1">
            <p className="font-semibold">
              Sufficiency Gate Notice: {elig.overall_status}
            </p>
            {elig.reasons.map((rs, i) => (
              <p key={i} className="text-amber-200/90">
                {rs}
              </p>
            ))}
          </div>
        </div>
      )}

      {createForecast.isError && (
        <ErrorBanner message={createForecast.error?.message || 'Forecast request failed'} />
      )}
      {seedNotice && (
        <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
          {seedNotice}
        </div>
      )}

      {latestRun && (
        <>
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">
                    {latestRun.product_title_snapshot} — Historical vs Predicted ({latestRun.currency_code})
                  </CardTitle>
                  <CardDescription>
                    Model: {latestRun.model_key} ({latestRun.model_version}) · Cutoff:{' '}
                    {formatTimestamp(latestRun.training_cutoff)} · Horizon: {latestRun.horizon_days}d
                  </CardDescription>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <EligibilityBadge status={latestRun.eligibility_status} />
                  <ConfidenceTierBadge tier={latestRun.confidence_tier} />
                  {latestRun.predictions.length > 0 && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void handleSeedSimulation(latestRun.id)}
                    >
                      Use in Simulation
                      <ArrowRight className="ml-1.5 h-3.5 w-3.5" />
                    </Button>
                  )}
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {chartRows.length > 0 && latestRun.predictions.length > 0 ? (
                <div className="h-72 w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={chartRows} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
                      <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
                      <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                      <YAxis stroke="#94a3b8" fontSize={11} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          borderColor: '#334155',
                          color: '#f8fafc',
                          fontSize: 12,
                        }}
                      />
                      {cutoffDate && (
                        <ReferenceLine
                          x={cutoffDate}
                          stroke="#64748b"
                          strokeDasharray="4 4"
                          label={{ value: 'Cutoff', fill: '#94a3b8', fontSize: 10 }}
                        />
                      )}
                      <Area
                        type="monotone"
                        dataKey="intervalBand"
                        stroke="none"
                        fill="#3b82f6"
                        fillOpacity={0.18}
                        name="90% Empirical Interval"
                        connectNulls={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="historicalPrice"
                        stroke="#10b981"
                        strokeWidth={2}
                        dot={{ r: 3 }}
                        name="Historical Observed"
                        connectNulls={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="predictedPrice"
                        stroke="#3b82f6"
                        strokeWidth={2}
                        strokeDasharray="5 5"
                        dot={{ r: 3 }}
                        name="Forecast Estimate"
                        connectNulls={false}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="rounded-md border border-border bg-slate-900/50 p-4 text-xs text-slate-300">
                  <p className="font-medium text-slate-100">
                    No synthetic forecast trajectory emitted ({latestRun.eligibility_status})
                  </p>
                  <p className="mt-1 text-slate-400">{latestRun.narrative_summary}</p>
                </div>
              )}

              <div className="grid gap-4 md:grid-cols-2">
                <div className="rounded-md border border-border bg-slate-900/40 p-3 text-xs">
                  <p className="mb-2 flex items-center gap-1.5 font-semibold text-slate-200">
                    <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                    Confidence Factor Breakdown
                  </p>
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-slate-400">
                    {Object.entries(latestRun.confidence_factors).map(([k, v]) => (
                      <div key={k} className="contents">
                        <dt className="truncate font-mono">{k}</dt>
                        <dd className="text-right text-slate-200">
                          {v === null || v === undefined ? '—' : String(v)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
                <div className="rounded-md border border-border bg-slate-900/40 p-3 text-xs text-slate-300">
                  <p className="mb-1.5 font-semibold text-slate-200">
                    Methodology & Disclosed Limitations
                  </p>
                  <p className="text-slate-400">{latestRun.interval_methodology}</p>
                  {latestRun.limitations.length > 0 && (
                    <ul className="mt-2 list-disc space-y-1 pl-4 text-amber-200/90">
                      {latestRun.limitations.map((lim, idx) => (
                        <li key={idx}>{lim}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
