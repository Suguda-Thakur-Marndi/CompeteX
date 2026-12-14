import { PageHeader } from '@/components/PageHeader'
import { InsightsModule } from '@/modules/insights/InsightsModule'

export function AiInsightsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence Module"
        title="AI Insights"
        description="Synthesized competitive signals, assortment opportunities, and strategic market briefs."
      />
      <InsightsModule />
    </div>
  )
}
