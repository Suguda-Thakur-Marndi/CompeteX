import { AlertTriangle, Calculator, CheckCircle2, Eye, Sparkles } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import type {
  ApprovalStatus,
  ApprovalType,
  AutonomousExecutionStatus,
  AutonomousRecommendationPriority,
  EvidenceClassification,
  PlanApprovalStatus,
  QAStatus,
  RecommendationApprovalStatus,
} from '@/types/autonomousResearch'

const CLASSIFICATION_CONFIG: Record<
  EvidenceClassification,
  {
    label: string
    variant: 'success' | 'default' | 'warning' | 'muted'
    className?: string
    hint: string
    icon: typeof Eye
  }
> = {
  OBSERVED_FACT: {
    label: 'OBSERVED_FACT',
    variant: 'success',
    hint: 'Direct source/DB observation anchored to persisted evidence',
    icon: Eye,
  },
  CALCULATED_RESULT: {
    label: 'CALCULATED_RESULT',
    variant: 'default',
    hint: 'Deterministic Decimal analytics, simulation, or forecast output',
    icon: Calculator,
  },
  ASSUMPTION: {
    label: 'ASSUMPTION',
    variant: 'warning',
    hint: 'Explicit user parameter, boundary constraint, or unavailable-data disclosure',
    icon: AlertTriangle,
  },
  AI_INTERPRETATION: {
    label: 'AI_INTERPRETATION (Non-factual)',
    variant: 'muted',
    className: 'border-dashed border-violet-400/40 bg-violet-500/10 text-violet-200',
    hint: 'LLM framing narrative — never presented as observed market truth',
    icon: Sparkles,
  },
}

export function EvidenceClassificationBadge({
  classification,
}: {
  classification: EvidenceClassification
}) {
  const cfg = CLASSIFICATION_CONFIG[classification]
  const Icon = cfg.icon
  return (
    <Badge variant={cfg.variant} className={cfg.className} title={cfg.hint}>
      <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
      {cfg.label}
    </Badge>
  )
}

export function ClassificationLegend() {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-[#0b1220] px-3 py-2 text-xs text-slate-400">
      <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
        Epistemic Taxonomy:
      </span>
      {(['OBSERVED_FACT', 'CALCULATED_RESULT', 'ASSUMPTION', 'AI_INTERPRETATION'] as const).map(
        (key) => (
          <EvidenceClassificationBadge key={key} classification={key} />
        ),
      )}
    </div>
  )
}

const EXEC_STATUS_MAP: Record<
  AutonomousExecutionStatus,
  { label: string; variant: 'muted' | 'default' | 'success' | 'warning' | 'danger' }
> = {
  pending: { label: 'Pending', variant: 'muted' },
  queued: { label: 'Queued', variant: 'muted' },
  running: { label: 'Running', variant: 'default' },
  paused: { label: 'Paused', variant: 'warning' },
  awaiting_approval: { label: 'Awaiting Approval', variant: 'warning' },
  completed: { label: 'Completed', variant: 'success' },
  partially_completed: { label: 'Partial', variant: 'warning' },
  failed: { label: 'Failed', variant: 'danger' },
  cancelled: { label: 'Cancelled', variant: 'muted' },
}

export function AutonomousExecutionStatusBadge({
  status,
}: {
  status: AutonomousExecutionStatus
}) {
  const cfg = EXEC_STATUS_MAP[status] ?? { label: status, variant: 'muted' as const }
  return <Badge variant={cfg.variant}>{cfg.label}</Badge>
}

const APPROVAL_STATUS_MAP: Record<
  ApprovalStatus,
  { label: string; variant: 'warning' | 'success' | 'danger' | 'muted' }
> = {
  pending: { label: 'Pending Review', variant: 'warning' },
  approved: { label: 'Approved', variant: 'success' },
  rejected: { label: 'Rejected', variant: 'danger' },
  expired: { label: 'Expired', variant: 'muted' },
  cancelled: { label: 'Cancelled', variant: 'muted' },
}

export function ApprovalStatusBadge({ status }: { status: ApprovalStatus }) {
  const cfg = APPROVAL_STATUS_MAP[status] ?? { label: status, variant: 'muted' as const }
  return <Badge variant={cfg.variant}>{cfg.label}</Badge>
}

const APPROVAL_TYPE_LABELS: Record<ApprovalType, string> = {
  budget_exceeded: 'Budget Exceeded',
  plan_scope: 'Plan Scope',
  scope_change: 'Scope Change',
  consequential_action: 'Consequential Action',
  strategic_recommendation: 'Strategic Recommendation',
}

export function ApprovalTypeBadge({ approvalType }: { approvalType: ApprovalType }) {
  return (
    <Badge variant="default" className="font-mono text-[11px]">
      {APPROVAL_TYPE_LABELS[approvalType] ?? approvalType}
    </Badge>
  )
}

export function PlanApprovalBadge({ status }: { status: PlanApprovalStatus }) {
  if (status === 'approved') return <Badge variant="success">Plan Approved</Badge>
  if (status === 'pending') return <Badge variant="warning">Needs Approval</Badge>
  if (status === 'rejected') return <Badge variant="danger">Plan Rejected</Badge>
  return <Badge variant="muted">No Pre-Gate</Badge>
}

export function RecommendationApprovalBadge({
  status,
}: {
  status: RecommendationApprovalStatus
}) {
  if (status === 'approved') {
    return (
      <Badge variant="success">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        Approved
      </Badge>
    )
  }
  if (status === 'rejected') return <Badge variant="danger">Rejected</Badge>
  if (status === 'pending') return <Badge variant="warning">Pending Decision</Badge>
  return <Badge variant="muted">Advisory</Badge>
}

export function PriorityBadge({ priority }: { priority: AutonomousRecommendationPriority }) {
  const variant =
    priority === 'critical'
      ? 'danger'
      : priority === 'high'
        ? 'warning'
        : priority === 'medium'
          ? 'default'
          : 'muted'
  return <Badge variant={variant}>{priority.toUpperCase()}</Badge>
}

export function QaStatusBadge({ status }: { status: QAStatus | string }) {
  const variant =
    status === 'verified'
      ? 'success'
      : status === 'needs_review'
        ? 'warning'
        : status === 'rejected'
          ? 'danger'
          : 'muted'
  return <Badge variant={variant}>QA: {status}</Badge>
}
