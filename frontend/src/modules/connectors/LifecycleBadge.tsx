import { Badge } from '@/components/ui/badge'
import type {
  AvailabilityState,
  ConnectorLifecycleState,
  MatchClassification,
} from '@/types/connector'

const LIFECYCLE_MAP: Record<
  ConnectorLifecycleState,
  { label: string; variant: 'success' | 'default' | 'warning' | 'danger' | 'muted' }
> = {
  ACTIVE: { label: 'ACTIVE', variant: 'success' },
  CONFIGURED: { label: 'CONFIGURED', variant: 'default' },
  NOT_CONFIGURED: { label: 'NOT CONFIGURED', variant: 'muted' },
  AUTHENTICATION_REQUIRED: { label: 'AUTH REQUIRED', variant: 'warning' },
  PERMISSION_REQUIRED: { label: 'PERMISSION REQUIRED', variant: 'warning' },
  DEGRADED: { label: 'DEGRADED', variant: 'warning' },
  RATE_LIMITED: { label: 'RATE LIMITED', variant: 'warning' },
  DISABLED: { label: 'DISABLED', variant: 'muted' },
  ERROR: { label: 'ERROR', variant: 'danger' },
}

const AVAILABILITY_MAP: Record<
  AvailabilityState,
  { label: string; variant: 'success' | 'default' | 'warning' | 'danger' | 'muted' }
> = {
  AVAILABLE: { label: 'AVAILABLE', variant: 'success' },
  PARTIALLY_AVAILABLE: { label: 'PARTIAL', variant: 'default' },
  INSUFFICIENT_DATA: { label: 'INSUFFICIENT DATA', variant: 'warning' },
  STALE: { label: 'STALE', variant: 'warning' },
  PERMISSION_REQUIRED: { label: 'PERMISSION REQUIRED', variant: 'warning' },
  UNAVAILABLE: { label: 'UNAVAILABLE', variant: 'danger' },
}

const MATCH_MAP: Record<
  MatchClassification,
  { label: string; variant: 'success' | 'default' | 'warning' | 'danger' | 'muted' }
> = {
  EXACT_MATCH: { label: 'EXACT MATCH', variant: 'success' },
  STRONG_MATCH: { label: 'STRONG MATCH', variant: 'default' },
  POSSIBLE_MATCH: { label: 'POSSIBLE MATCH', variant: 'warning' },
  UNVERIFIED: { label: 'UNVERIFIED', variant: 'muted' },
  REJECTED: { label: 'REJECTED', variant: 'danger' },
}

export function ConnectorLifecycleBadge({ state }: { state: ConnectorLifecycleState }) {
  const cfg = LIFECYCLE_MAP[state] ?? { label: state, variant: 'muted' as const }
  return <Badge variant={cfg.variant}>{cfg.label}</Badge>
}

export function AvailabilityStateBadge({ state }: { state: AvailabilityState }) {
  const cfg = AVAILABILITY_MAP[state] ?? { label: state, variant: 'muted' as const }
  return <Badge variant={cfg.variant}>{cfg.label}</Badge>
}

export function MatchClassificationBadge({ classification }: { classification: MatchClassification }) {
  const cfg = MATCH_MAP[classification] ?? { label: classification, variant: 'muted' as const }
  return <Badge variant={cfg.variant}>{cfg.label}</Badge>
}
