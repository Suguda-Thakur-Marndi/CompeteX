import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { RefreshCw, Wifi, WifiOff } from 'lucide-react'
import { Button } from '@/components/ui/button'

export function NetworkStatusBanner() {
  const queryClient = useQueryClient()
  const [isOnline, setIsOnline] = useState<boolean>(() =>
    typeof navigator === 'undefined' ? true : navigator.onLine,
  )
  const [justReconnected, setJustReconnected] = useState(false)

  useEffect(() => {
    const handleOnline = () => {
      setIsOnline(true)
      setJustReconnected(true)
      void queryClient.invalidateQueries()
    }
    const handleOffline = () => {
      setIsOnline(false)
      setJustReconnected(false)
    }

    window.addEventListener('online', handleOnline)
    window.addEventListener('offline', handleOffline)
    return () => {
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
    }
  }, [queryClient])

  useEffect(() => {
    if (!justReconnected) {
      return
    }
    const timer = window.setTimeout(() => setJustReconnected(false), 4000)
    return () => window.clearTimeout(timer)
  }, [justReconnected])

  if (isOnline && !justReconnected) {
    return null
  }

  if (!isOnline) {
    return (
      <div
        role="status"
        aria-live="assertive"
        className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-500/40 bg-amber-950/60 px-4 py-2 text-xs text-amber-100 sm:px-6"
      >
        <div className="flex items-center gap-2">
          <WifiOff className="h-4 w-4 shrink-0 text-amber-300" aria-hidden="true" />
          <span>
            You appear to be offline. Live research updates and API actions are paused until
            connectivity returns.
          </span>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-7 border-amber-500/40 text-xs text-amber-100 hover:bg-amber-900/50"
          onClick={() => void queryClient.invalidateQueries()}
        >
          <RefreshCw className="h-3 w-3" aria-hidden="true" />
          Retry
        </Button>
      </div>
    )
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-2 border-b border-emerald-500/30 bg-emerald-950/50 px-4 py-1.5 text-xs text-emerald-200 sm:px-6"
    >
      <Wifi className="h-3.5 w-3.5 shrink-0 text-emerald-300" aria-hidden="true" />
      <span>Connection restored. Syncing latest workspace data.</span>
    </div>
  )
}
