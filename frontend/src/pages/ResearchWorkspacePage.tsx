import { PageHeader } from '@/components/PageHeader'
import { ResearchWorkspaceModule } from '@/modules/research/ResearchWorkspaceModule'

export function ResearchWorkspacePage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operations"
        title="Research Workspace"
        description="Define and organize competitor intelligence projects scoped to your active organization and target markets."
      />
      <ResearchWorkspaceModule />
    </div>
  )
}
