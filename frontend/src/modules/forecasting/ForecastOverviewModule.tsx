import { Link } from 'react-router-dom'
import { Activity, AlertTriangle, CheckCircle2, Info, LineChart, ShieldAlert } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useAuth } from '@/hooks/useAuth'
import { useForecastEligibility, useForecastOverview } from '@/hooks/useForecasting'
import { formatTimestamp } from '@/lib/utils'
import {
  AnomalySeverityBadge,
  ConfidenceTierBadge,
  EligibilityBadge,
  ModelValidationBadge,
} from '@/modules/forecasting/ForecastBadges'

export function ForecastOverviewModule() {
  const { activeOrganization } = useAuth()
  const overviewQuery = useForecastOverview(activeOrganization?.id)
  const eligibilityQuery = useForecastEligibility(activeOrganization?.id)

  if (overviewQuery.isLoading) {
    return <LoadingState label="Loading predictive intelligence overview..." />
  }

  if (overviewQuery.isError) {
    return (
      <ErrorBanner
        message={overviewQuery.error?.message || 'Unable to load forecasting overview'}
        onRetry={() => void overviewQuery.refetch()}
      />
    )
  }

  const ov = overviewQuery.data
  if (!ov || ov.total_products === 0) {
    return (
      <EmptyState
        icon={LineChart}
        title="No product price histories recorded yet"
        description="Collect product and pricing observations via Research or Connectors before running predictive models."
        action={
          <Button asChild size="sm">
            <Link to="/connectors">Go to Connectors</Link>
          </Button>
        }
      />
    )
  }

  const eligItems = eligibilityQuery.data?.items ?? []

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3 rounded-lg border border-blue-500/30 bg-blue-500/10 p-3 text-xs text-blue-200">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-400" />
        <p>{ov.disclaimer}</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Catalog Products</CardDescription>
            <CardTitle className="text-2xl">{ov.total_products}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-slate-400">
            Audited up to current cutoff
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Forecast Eligible</CardDescription>
            <CardTitle className="text-2xl text-emerald-400">
              {ov.eligible_products_count}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-slate-400">
            Limited history: {ov.limited_history_count}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Insufficient / Stale</CardDescription>
            <CardTitle className="text-2xl text-amber-300">
              {ov.insufficient_data_count + ov.stale_or_invalid_count}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-slate-400">
            Gated against hallucinated lines
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Persisted Forecasts</CardDescription>
            <CardTitle className="text-2xl">{ov.completed_runs_count}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-slate-400">
            Active queued/running: {ov.active_runs_count}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Open Anomalies</CardDescription>
            <CardTitle className="text-2xl text-rose-400">{ov.open_anomalies_count}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-slate-400">
            Validated models: {ov.validated_models_count} / {ov.model_statuses.length}
          </CardContent>
        </Card>
      </div>

      <div className="flex flex-wrap gap-2">
        <Button asChild size="sm">
          <Link to="/forecasting/prices">Open Price Forecaster</Link>
        </Button>
        <Button asChild size="sm" variant="outline">
          <Link to="/forecasting/models">Inspect Model Backtests</Link>
        </Button>
        <Button asChild size="sm" variant="outline">
          <Link to="/forecasting/anomalies">Open Anomaly Center</Link>
        </Button>
        <Button asChild size="sm" variant="outline">
          <Link to="/forecasting/competitors">Competitor Price Trends</Link>
        </Button>
        <Button asChild size="sm" variant="outline">
          <Link to="/forecasting/discounts">Discounts & Availability</Link>
        </Button>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              Data Sufficiency & Eligibility Audit
            </CardTitle>
            <CardDescription>
              Products audited strictly on distinct observation days and quality
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {eligItems.slice(0, 6).map((item) => (
              <div
                key={item.product_id}
                className="flex flex-col gap-1.5 rounded-md border border-border bg-slate-900/40 p-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-slate-100">
                    {item.product_title}
                  </p>
                  <p className="text-xs text-slate-400">
                    {item.distinct_days} distinct day(s) · {item.observation_count} obs ·{' '}
                    {item.currency_code} · freshness {item.data_freshness}
                  </p>
                </div>
                <EligibilityBadge status={item.overall_status} />
              </div>
            ))}
          </CardContent>
        </Card>

        <Card className="min-w-0">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Activity className="h-4 w-4 text-blue-400" />
              Model Registry Validation Status
            </CardTitle>
            <CardDescription>
              Models enter VALIDATED strictly after backtest improvement over Naive
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {ov.model_statuses.map((m) => (
              <div
                key={m.model_key}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-slate-900/40 px-3 py-2"
              >
                <span className="min-w-0 truncate font-mono text-xs text-slate-200">{m.model_key}</span>
                <ModelValidationBadge status={m.validation_status} />
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <LineChart className="h-4 w-4 text-blue-400" />
              Recent Forecast Runs
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {ov.recent_runs.length === 0 ? (
              <p className="text-sm text-slate-400">
                No forecast runs persisted yet. Select a product in Price Forecasting to inspect eligibility or run a forecast.
              </p>
            ) : (
              ov.recent_runs.slice(0, 5).map((r) => (
                <div
                  key={r.id}
                  className="rounded-md border border-border bg-slate-900/40 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="min-w-0 break-words font-medium text-slate-100">
                      {r.product_title_snapshot}
                    </span>
                    <div className="flex items-center gap-2">
                      <EligibilityBadge status={r.eligibility_status} />
                      <ConfidenceTierBadge tier={r.confidence_tier} />
                    </div>
                  </div>
                  <p className="mt-1 break-words text-slate-400">
                    Model: {r.model_key} · Horizon: {r.horizon_days}d · Status: {r.status} ·{' '}
                    {formatTimestamp(r.created_at)}
                  </p>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="min-w-0">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldAlert className="h-4 w-4 text-rose-400" />
              Recent Anomalies
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {ov.recent_anomalies.length === 0 ? (
              <p className="text-sm text-slate-400">
                No anomalies detected in persisted observations. Open Anomaly Center to trigger a statistical scan.
              </p>
            ) : (
              ov.recent_anomalies.slice(0, 5).map((a) => (
                <div
                  key={a.id}
                  className="rounded-md border border-border bg-slate-900/40 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 font-medium text-slate-100">
                      <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                      {a.anomaly_type}
                    </span>
                    <AnomalySeverityBadge severity={a.severity} />
                  </div>
                  <p className="mt-1 break-words text-slate-300">{a.summary}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
