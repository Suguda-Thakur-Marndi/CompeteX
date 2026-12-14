import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'

interface EmptyStateProps {
  icon: LucideIcon
  title: string
  description: string
  action?: ReactNode
  badge?: string
  className?: string
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  badge,
  className,
}: EmptyStateProps) {
  return (
    <Card className={cn('border-dashed border-slate-700/80 bg-[#0d1524]/70', className)}>
      <CardContent className="flex flex-col items-center justify-center px-6 py-12 text-center">
        <div className="mb-4 flex h-11 w-11 items-center justify-center rounded-lg border border-border bg-[#162033] text-slate-300">
          <Icon className="h-5 w-5" aria-hidden="true" />
        </div>
        {badge && (
          <span className="mb-2 rounded-full border border-slate-700 bg-slate-800/80 px-2.5 py-0.5 font-mono text-[11px] text-slate-300">
            {badge}
          </span>
        )}
        <h2 className="text-base font-semibold text-slate-100">{title}</h2>
        <p className="mt-1.5 max-w-md text-sm text-slate-400 leading-relaxed">{description}</p>
        {action && <div className="mt-5">{action}</div>}
      </CardContent>
    </Card>
  )
}
