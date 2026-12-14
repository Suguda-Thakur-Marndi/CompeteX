import { PageHeader } from '@/components/PageHeader'
import { PricingModule } from '@/modules/pricing/PricingModule'

export function PriceIntelligencePage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence Module"
        title="Price Intelligence"
        description="Cross-market competitor pricing telemetry, currency spreads, and promotional tracking."
      />
      <PricingModule />
    </div>
  )
}
