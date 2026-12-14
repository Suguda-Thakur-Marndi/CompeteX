import { Badge } from '@/components/ui/badge'
import type { CollectionJobStatus, DataQualityStatus } from '@/types/collection'
import type { ProjectStatus } from '@/types/project'

const PROJECT_STATUS_MAP: Record<
  ProjectStatus,
  { label: string; variant: 'muted' | 'default' | 'warning' }
> = {
  draft: { label: 'Draft', variant: 'muted' },
  configured: { label: 'Configured', variant: 'default' },
  archived: { label: 'Archived', variant: 'warning' },
}

const JOB_STATUS_MAP: Record<
  CollectionJobStatus,
  { label: string; variant: 'muted' | 'default' | 'success' | 'warning' | 'danger' }
> = {
  pending: { label: 'Pending', variant: 'muted' },
  queued: { label: 'Queued', variant: 'muted' },
  running: { label: 'Running', variant: 'default' },
  completed: { label: 'Completed', variant: 'success' },
  partially_completed: { label: 'Partial', variant: 'warning' },
  failed: { label: 'Failed', variant: 'danger' },
  cancelled: { label: 'Cancelled', variant: 'muted' },
}

const QUALITY_STATUS_MAP: Record<
  DataQualityStatus,
  { label: string; variant: 'success' | 'warning' | 'danger' }
> = {
  valid: { label: 'Valid', variant: 'success' },
  partial: { label: 'Partial', variant: 'warning' },
  invalid: { label: 'Invalid', variant: 'danger' },
}

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  const config = PROJECT_STATUS_MAP[status]
  return <Badge variant={config.variant}>{config.label}</Badge>
}

export function CollectionJobStatusBadge({ status }: { status: CollectionJobStatus }) {
  const config = JOB_STATUS_MAP[status]
  return <Badge variant={config.variant}>{config.label}</Badge>
}

export function DataQualityBadge({ status }: { status: DataQualityStatus }) {
  const config = QUALITY_STATUS_MAP[status]
  return <Badge variant={config.variant}>{config.label}</Badge>
}

export function HealthBadge({
  status,
  latencyMs,
}: {
  status: 'healthy' | 'unhealthy' | 'checking'
  latencyMs?: number
}) {
  if (status === 'checking') {
    return <Badge variant="muted">Checking…</Badge>
  }
  if (status === 'unhealthy') {
    return <Badge variant="danger">Offline</Badge>
  }
  return (
    <Badge variant="success">
      Healthy{latencyMs !== undefined ? ` · ${latencyMs.toFixed(1)} ms` : ''}
    </Badge>
  )
}
