import { PageHeader } from '@/components/PageHeader'
import { MarketsModule } from '@/modules/markets/MarketsModule'

export function GlobalMarketsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence Module"
        title="Global Markets"
        description="Regional e-commerce market definitions, ISO currencies, and target marketplace domains."
      />
      <MarketsModule />
    </div>
  )
}
