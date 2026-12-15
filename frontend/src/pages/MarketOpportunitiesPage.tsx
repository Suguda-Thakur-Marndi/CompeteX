import { PageHeader } from '@/components/PageHeader'
import { MarketOpportunitiesModule } from '@/modules/opportunities/MarketOpportunitiesModule'

export function MarketOpportunitiesPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Market Opportunities"
        description="Deterministic positioning, pricing dispersion, specification, availability, and regional gaps grounded in verified observations."
      />
      <MarketOpportunitiesModule />
    </div>
  )
}
