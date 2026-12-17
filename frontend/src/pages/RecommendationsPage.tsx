import { PageHeader } from '@/components/PageHeader'
import { RecommendationsModule } from '@/modules/strategic/RecommendationsModule'

export function RecommendationsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Phase 6 · Action Prioritization"
        title="Strategic Recommendations"
        description="Evidence-weighted actions derived deterministically from verified pricing, product positioning, competitor shifts, and review observations."
      />
      <RecommendationsModule />
    </div>
  )
}
