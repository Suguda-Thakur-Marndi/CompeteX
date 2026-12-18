import { PageHeader } from '@/components/PageHeader'
import { PriceForecastingModule } from '@/modules/forecasting/PriceForecastingModule'

export function PriceForecastingPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Predictive Intelligence"
        title="Price Forecasting"
        description="Cutoff-strict historical vs projected prices with 90% empirical prediction intervals and explicit insufficiency gates."
      />
      <PriceForecastingModule />
    </div>
  )
}
