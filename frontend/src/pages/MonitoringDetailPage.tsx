import { PageHeader } from '@/components/PageHeader'
import { MonitoringDetailModule } from '@/modules/monitoring/MonitoringDetailModule'

export function MonitoringDetailPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Monitoring Details"
        description="Execution timeline, persisted baseline checkpoints, evidence links, and source error diagnostics."
      />
      <MonitoringDetailModule />
    </div>
  )
}
