import { PageHeader } from '@/components/PageHeader'
import { CompetitorForecastModule } from '@/modules/forecasting/CompetitorForecastModule'

export function CompetitorTrendsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Predictive Intelligence"
        title="Competitor Price Trends"
        description="Competitor movement stability, historical volatility, and forecast readiness without unverified intent speculation."
      />
      <CompetitorForecastModule />
    </div>
  )
}
