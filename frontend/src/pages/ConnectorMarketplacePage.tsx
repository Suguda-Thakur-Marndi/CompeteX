import { PageHeader } from '@/components/PageHeader'
import { ConnectorMarketplaceModule } from '@/modules/connectors/ConnectorMarketplaceModule'

export function ConnectorMarketplacePage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 8 · Multi-Source Ecosystem"
        title="Connector Marketplace & Configurations"
        description="Configure permissioned product, search/shopping, feed, review, and currency intelligence adapters with encrypted credentials and Source Policy governance."
      />
      <ConnectorMarketplaceModule />
    </div>
  )
}
