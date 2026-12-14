import type { ReactNode } from 'react'
import { Radar } from 'lucide-react'

interface AuthLayoutProps {
  title: string
  subtitle: string
  children: ReactNode
}

export function AuthLayout({ title, subtitle, children }: AuthLayoutProps) {
  return (
    <div className="flex min-h-screen flex-col justify-center bg-background px-4 py-12 sm:px-6 lg:px-8">
      <div className="mx-auto w-full max-w-md space-y-6">
        <div className="flex flex-col items-center text-center">
          <div className="mb-4 flex h-11 w-11 items-center justify-center rounded-lg border border-blue-500/30 bg-[#111a2b] text-blue-400">
            <Radar className="h-5 w-5" aria-hidden="true" />
          </div>
          <p className="font-mono text-[11px] font-medium uppercase tracking-widest text-blue-400">
            CompeteX AI Observatory
          </p>
          <h1 className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-100">{title}</h1>
          <p className="mt-1 text-sm text-slate-400">{subtitle}</p>
        </div>

        <div className="rounded-lg border border-border bg-card p-6 shadow-sm">{children}</div>
      </div>
    </div>
  )
}
