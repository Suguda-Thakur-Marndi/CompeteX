import { PageHeader } from '@/components/PageHeader'
import { ConnectorDetailModule } from '@/modules/connectors/ConnectorDetailModule'

export function ConnectorDetailPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 8 · Connector Telemetry"
        title="Connector Governance, Health & Syncs"
        description="Verify live provider connectivity, toggle Source Policy permissions, trigger manual syncs, and audit stage logs."
      />
      <ConnectorDetailModule />
    </div>
  )
}
