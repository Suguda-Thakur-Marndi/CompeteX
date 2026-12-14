import { PageHeader } from '@/components/PageHeader'
import { SourcesModule } from '@/modules/sources/SourcesModule'

export function DataSourcesPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Data Acquisition"
        title="Data Sources"
        description="Registered product and pricing connectors, supported regional markets, and collection permissions."
      />
      <SourcesModule />
    </div>
  )
}
