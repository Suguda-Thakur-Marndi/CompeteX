import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'
import { reportFrontendError } from '@/lib/errorTracking'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

interface ErrorBoundaryProps {
  children: ReactNode
  scope?: string
  resetKey?: string
}

interface ErrorBoundaryState {
  hasError: boolean
  message: string
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = {
    hasError: false,
    message: '',
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: import.meta.env.DEV
        ? error.message || 'An unexpected rendering error occurred.'
        : 'This view encountered an unexpected issue. You can retry without losing saved work.',
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    const scrubbed = reportFrontendError(error, this.props.scope ?? 'app')
    if (import.meta.env.DEV && info.componentStack) {
      console.error(`[ErrorBoundary:${scrubbed.scope}]`, scrubbed.message)
    }
  }

  componentDidUpdate(prevProps: ErrorBoundaryProps): void {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false, message: '' })
    }
  }

  private handleReset = (): void => {
    this.setState({ hasError: false, message: '' })
  }

  render(): ReactNode {
    if (!this.state.hasError) {
      return this.props.children
    }

    return (
      <div className="flex min-h-[280px] items-center justify-center p-6" role="alert">
        <Card className="w-full max-w-lg border-red-500/40 bg-red-950/20">
          <CardContent className="space-y-4 p-6">
            <div className="flex items-start gap-3">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-red-400" aria-hidden="true" />
              <div className="space-y-1">
                <h2 className="text-base font-semibold text-red-100">Something went wrong</h2>
                <p className="text-xs leading-relaxed text-red-200/80">{this.state.message}</p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="outline" size="sm" onClick={this.handleReset}>
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Try Again
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => window.location.reload()}
              >
                Reload Workspace
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    )
  }
}
