import { PageHeader } from '@/components/PageHeader'
import { ResearchHistoryModule } from '@/modules/research/ResearchHistoryModule'

export function ResearchHistoryPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operations"
        title="Research History"
        description="Timeline of configured research projects and future autonomous intelligence execution runs."
      />
      <ResearchHistoryModule />
    </div>
  )
}
