import { PageHeader } from '@/components/PageHeader'
import { ModelPerformanceModule } from '@/modules/forecasting/ModelPerformanceModule'

export function ModelPerformancePage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Predictive Intelligence"
        title="Model Performance & Backtesting"
        description="Rolling-origin time-series cross-validation metrics compared directly against Naive baselines."
      />
      <ModelPerformanceModule />
    </div>
  )
}
