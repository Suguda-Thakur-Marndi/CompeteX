import { PageHeader } from '@/components/PageHeader'
import { NotificationSettingsModule } from '@/modules/notifications/NotificationSettingsModule'

export function NotificationSettingsPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Notification Settings"
        description="Channel configuration status, severity filters, quiet hours, timezone routing, daily digest controls, and delivery ledger."
      />
      <NotificationSettingsModule />
    </div>
  )
}
