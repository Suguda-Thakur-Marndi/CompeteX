import { PageHeader } from '@/components/PageHeader'
import { DiscountIntelligenceModule } from '@/modules/forecasting/DiscountIntelligenceModule'

export function DiscountTrendsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Predictive Intelligence"
        title="Discount & Availability Intelligence"
        description="Historical baseline-compared discount patterns and descriptive stock availability trends."
      />
      <DiscountIntelligenceModule />
    </div>
  )
}
