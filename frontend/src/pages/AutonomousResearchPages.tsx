import { PageHeader } from '@/components/PageHeader'
import { ApprovalDetailModule } from '@/modules/autonomous_research/ApprovalDetailModule'
import { ApprovalInboxModule } from '@/modules/autonomous_research/ApprovalInboxModule'
import { AutonomousDashboardModule } from '@/modules/autonomous_research/AutonomousDashboardModule'
import { ExecutionWorkspaceShell } from '@/modules/autonomous_research/ExecutionWorkspaceShell'
import { ObjectiveBuilderModule } from '@/modules/autonomous_research/ObjectiveBuilderModule'
import { ProjectDetailModule } from '@/modules/autonomous_research/ProjectDetailModule'
import { ProjectsDirectoryModule } from '@/modules/autonomous_research/ProjectsDirectoryModule'

export function AutonomousResearchDashboardPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 10 · Autonomous Decision Engine"
        title="Autonomous Competitive Research"
        description="Conditional 9-agent orchestration grounded in verified source provenance, deterministic simulations, gated forecasting, and Human-in-the-Loop approvals."
      />
      <AutonomousDashboardModule />
    </div>
  )
}

export function AutonomousResearchProjectsPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 10 · Campaigns & Scope"
        title="Autonomous Research Projects"
        description="Create, configure, edit, and archive tenant-isolated competitive research campaigns."
      />
      <ProjectsDirectoryModule />
    </div>
  )
}

export function AutonomousResearchProjectDetailPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 10 · Project Details"
        title="Research Project & Execution Plans"
        description="Inspect market scope, objective revisions, Agent 1 execution plans, and run history."
      />
      <ProjectDetailModule />
    </div>
  )
}

export function AutonomousResearchBuilderPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 10 · Objective & Budget Builder"
        title="Configure Research Objective"
        description="Define competitive questions, markets, depth presets, and server-clamped agent budgets before previewing or launching."
      />
      <ObjectiveBuilderModule />
    </div>
  )
}

export function AutonomousResearchDetailPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 10 · Execution Workspace"
        title="Autonomous Execution & Intelligence Ledger"
        description="Monitor checkpointed agent telemetry, 4-class verified findings, source provenance, strategic recommendations, and report exports."
      />
      <ExecutionWorkspaceShell />
    </div>
  )
}

export function AutonomousResearchApprovalInboxPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 10 · Human-in-the-Loop Governance"
        title="Approval Inbox"
        description="Review plan scopes, budget escalations, scope expansions, consequential actions, and gated strategic recommendations."
      />
      <ApprovalInboxModule />
    </div>
  )
}

export function AutonomousResearchApprovalDetailPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 10 · Gate Inspection"
        title="Approval Request & Audit History"
        description="Inspect evidence anchors, expiration status, Separation-of-Duties policy, and decision audit transitions."
      />
      <ApprovalDetailModule />
    </div>
  )
}
