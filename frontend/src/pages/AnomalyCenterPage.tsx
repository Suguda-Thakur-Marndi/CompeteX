import { PageHeader } from '@/components/PageHeader'
import { AnomalyCenterModule } from '@/modules/forecasting/AnomalyCenterModule'

export function AnomalyCenterPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Predictive Intelligence"
        title="Anomaly Center"
        description="Statistical rolling z-score, MAD, divergence, and quality anomaly detection separated cleanly from valid market shifts."
      />
      <AnomalyCenterModule />
    </div>
  )
}
