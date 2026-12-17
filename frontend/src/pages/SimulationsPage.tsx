import { PageHeader } from '@/components/PageHeader'
import { SimulationsModule } from '@/modules/simulation/SimulationsModule'

export function SimulationsPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 7 · What-If Planning"
        title="Competitive Strategy Simulations"
        description="Deterministic what-if pricing, discounting, feature-gap, and market-entry models grounded strictly in verified baselines."
      />
      <SimulationsModule />
    </div>
  )
}
