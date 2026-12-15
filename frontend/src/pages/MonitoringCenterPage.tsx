import { PageHeader } from '@/components/PageHeader'
import { MonitoringCenterModule } from '@/modules/monitoring/MonitoringCenterModule'

export function MonitoringCenterPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Monitoring Center"
        description="Configure continuous monitoring schedules, track execution locks, inspect source health, and surface recent changes."
      />
      <MonitoringCenterModule />
    </div>
  )
}
