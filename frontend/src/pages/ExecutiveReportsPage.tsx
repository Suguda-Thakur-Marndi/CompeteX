import { PageHeader } from '@/components/PageHeader'
import { ExecutiveReportsModule } from '@/modules/strategic/ExecutiveReportsModule'

export function ExecutiveReportsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Phase 6 · Briefings"
        title="Executive Strategy Reports"
        description="Generate, inspect, and export auditable competitive strategy briefs with source provenance and explicit limitations."
      />
      <ExecutiveReportsModule />
    </div>
  )
}
