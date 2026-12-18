import { PageHeader } from '@/components/PageHeader'
import { ForecastOverviewModule } from '@/modules/forecasting/ForecastOverviewModule'

export function ForecastingOverviewPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Predictive Intelligence"
        title="Forecasting Overview"
        description="Data sufficiency distribution, persisted deterministic price forecasts, model validation readiness, and market anomalies."
      />
      <ForecastOverviewModule />
    </div>
  )
}
