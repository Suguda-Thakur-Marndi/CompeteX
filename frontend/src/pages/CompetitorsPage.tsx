import { PageHeader } from '@/components/PageHeader'
import { CompetitorsModule } from '@/modules/competitors/CompetitorsModule'

export function CompetitorsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence Module"
        title="Competitors"
        description="Directory of competing e-commerce brands discovered across target categories and regional marketplaces."
      />
      <CompetitorsModule />
    </div>
  )
}
