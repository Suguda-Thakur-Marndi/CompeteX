import { PageHeader } from '@/components/PageHeader'
import { DashboardOverviewModule } from '@/modules/dashboard/DashboardOverviewModule'

export function DashboardPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence Observatory"
        title="Dashboard Overview"
        description="Operational summary of configured research projects, target markets, and core system diagnostics."
      />
      <DashboardOverviewModule />
    </div>
  )
}
