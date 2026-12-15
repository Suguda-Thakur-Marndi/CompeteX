import { PageHeader } from '@/components/PageHeader'
import { ChangeIntelligenceModule } from '@/modules/changes/ChangeIntelligenceModule'

export function ChangeIntelligencePage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Change Intelligence"
        description="Verified price, availability, product metadata, catalog, and data-quality transitions with full observation provenance."
      />
      <ChangeIntelligenceModule />
    </div>
  )
}
