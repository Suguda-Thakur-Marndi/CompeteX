import { PageHeader } from '@/components/PageHeader'
import { DataCoverageModule } from '@/modules/connectors/DataCoverageModule'

export function DataCoveragePage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 8 · Global Intelligence"
        title="Global Data Coverage & Quality"
        description="Transparent market, provider, merchant, category, and attribute completeness metrics measured strictly from persisted observations."
      />
      <DataCoverageModule />
    </div>
  )
}
