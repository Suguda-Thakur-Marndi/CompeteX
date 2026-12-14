import { PageHeader } from '@/components/PageHeader'
import { ReviewsModule } from '@/modules/reviews/ReviewsModule'

export function ReviewIntelligencePage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence Module"
        title="Review Intelligence"
        description="Customer sentiment patterns, rating trajectories, and product feedback themes."
      />
      <ReviewsModule />
    </div>
  )
}
