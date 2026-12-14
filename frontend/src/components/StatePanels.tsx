import { AlertCircle, Loader2, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

export function LoadingState({ label = 'Loading intelligence workspace...' }: { label?: string }) {
  return (
    <div
      className="flex min-h-[220px] flex-col items-center justify-center gap-3 rounded-lg border border-border bg-[#0d1524]/50 p-8"
      role="status"
      aria-live="polite"
    >
      <Loader2 className="h-5 w-5 animate-spin text-blue-400" aria-hidden="true" />
      <p className="text-sm text-slate-400">{label}</p>
    </div>
  )
}

interface ErrorBannerProps {
  title?: string
  message: string
  onRetry?: () => void
}

export function ErrorBanner({
  title = 'Unable to load data',
  message,
  onRetry,
}: ErrorBannerProps) {
  return (
    <Card className="border-red-500/40 bg-red-950/20" role="alert">
      <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" aria-hidden="true" />
          <div className="space-y-0.5">
            <p className="text-sm font-medium text-red-200">{title}</p>
            <p className="text-xs text-red-300/80">{message}</p>
          </div>
        </div>
        {onRetry && (
          <Button type="button" variant="outline" size="sm" onClick={onRetry}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
