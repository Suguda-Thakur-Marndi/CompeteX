import { Badge } from '@/components/ui/badge'

export function EligibilityBadge({ status }: { status: string }) {
  switch (status) {
    case 'ELIGIBLE':
      return <Badge variant="success">ELIGIBLE</Badge>
    case 'LIMITED_HISTORY':
    case 'INSUFFICIENT_SEASONALITY':
      return <Badge variant="warning">{status}</Badge>
    case 'STALE_DATA':
    case 'INVALID_HISTORY':
    case 'MODEL_VALIDATION_FAILED':
      return <Badge variant="danger">{status}</Badge>
    default:
      return <Badge variant="muted">{status || 'INSUFFICIENT_DATA'}</Badge>
  }
}

export function ConfidenceTierBadge({ tier }: { tier: string }) {
  switch (tier) {
    case 'HIGH':
      return <Badge variant="success">HIGH CONFIDENCE</Badge>
    case 'MEDIUM':
      return <Badge variant="default">MEDIUM CONFIDENCE</Badge>
    case 'LOW':
      return <Badge variant="warning">LOW CONFIDENCE</Badge>
    default:
      return <Badge variant="muted">INSUFFICIENT</Badge>
  }
}

export function ModelValidationBadge({ status }: { status: string }) {
  switch (status) {
    case 'VALIDATED':
      return <Badge variant="success">VALIDATED</Badge>
    case 'OUTPERFORMED_BY_BASELINE':
      return <Badge variant="warning">OUTPERFORMED BY BASELINE</Badge>
    default:
      return <Badge variant="muted">NOT_VALIDATED</Badge>
  }
}

export function AnomalySeverityBadge({ severity }: { severity: string }) {
  switch (severity.toLowerCase()) {
    case 'critical':
    case 'high':
      return <Badge variant="danger">{severity.toUpperCase()}</Badge>
    case 'medium':
      return <Badge variant="warning">{severity.toUpperCase()}</Badge>
    default:
      return <Badge variant="muted">{severity.toUpperCase()}</Badge>
  }
}
