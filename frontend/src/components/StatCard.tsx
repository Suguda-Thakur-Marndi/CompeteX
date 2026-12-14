import type { LucideIcon } from 'lucide-react'
import { Card, CardContent } from '@/components/ui/card'

interface StatCardProps {
  label: string
  value: string | number
  hint: string
  icon: LucideIcon
}

export function StatCard({ label, value, hint, icon: Icon }: StatCardProps) {
  return (
    <Card className="bg-card">
      <CardContent className="p-5">
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</p>
          <div className="flex h-8 w-8 items-center justify-center rounded-md border border-border bg-[#162033] text-slate-300">
            <Icon className="h-4 w-4" aria-hidden="true" />
          </div>
        </div>
        <p className="mt-3 font-mono text-2xl font-semibold tracking-tight text-slate-100 tabular-nums">
          {value}
        </p>
        <p className="mt-1 text-xs text-slate-400">{hint}</p>
      </CardContent>
    </Card>
  )
}
