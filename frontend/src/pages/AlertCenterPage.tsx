import { PageHeader } from '@/components/PageHeader'
import { AlertCenterModule } from '@/modules/alerts/AlertCenterModule'

export function AlertCenterPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Alert Center"
        description="Rule-driven alert generation, duplicate cooldown suppression, acknowledgement triage, and automated research attribution."
      />
      <AlertCenterModule />
    </div>
  )
}
