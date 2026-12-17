import { PageHeader } from '@/components/PageHeader'
import { StrategicOverviewModule } from '@/modules/strategic/StrategicOverviewModule'

export function StrategyCenterPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Phase 6 · Strategic Intelligence"
        title="Strategic Decision Support Center"
        description="Competitor strengths & weaknesses, advisory pricing postures, tri-state feature gap analysis, and verified customer needs."
      />
      <StrategicOverviewModule />
    </div>
  )
}
