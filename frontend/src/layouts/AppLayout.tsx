import { Suspense } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import {
  Activity,
  BarChart3,
  Bell,
  BellRing,
  Bot,
  Building2,
  ClipboardCheck,
  Compass,
  Database,
  DollarSign,
  FileText,
  FlaskConical,
  FolderKanban,
  GitCommitHorizontal,
  GitMerge,
  Globe,
  History,
  LayoutDashboard,
  Lightbulb,
  LineChart,
  ListChecks,
  LogOut,
  MessageSquareText,
  Package,
  Percent,
  Plug,
  Radar,
  Radio,
  Settings,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Target,
  TrendingUp,
} from 'lucide-react'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { NetworkStatusBanner } from '@/components/NetworkStatusBanner'
import { LoadingState } from '@/components/StatePanels'
import { useAuth } from '@/hooks/useAuth'
import { useApiHealth, useDatabaseHealth, useRedisHealth } from '@/hooks/useHealth'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Sidebar,
  SidebarContent,
  SidebarProvider,
  SidebarTrigger,
} from '@/components/ui/sidebar'
import { useSidebar } from '@/components/ui/sidebarContext'

interface NavItem {
  label: string
  to: string
  icon: typeof LayoutDashboard
}

interface NavGroup {
  title: string
  items: NavItem[]
}

const NAV_GROUPS: NavGroup[] = [
  {
    title: 'Observatory',
    items: [
      { label: 'Dashboard Overview', to: '/', icon: LayoutDashboard },
      { label: 'Research Workspace', to: '/research', icon: FlaskConical },
      { label: 'Data Sources', to: '/sources', icon: Database },
      { label: 'Connectors', to: '/connectors', icon: Plug },
      { label: 'Data Coverage', to: '/data-coverage', icon: Globe },
      { label: 'Product Matching', to: '/product-matching', icon: GitMerge },
      { label: 'Research History', to: '/history', icon: History },
    ],
  },
  {
    title: 'Autonomous Agents',
    items: [
      { label: 'Autonomous Research', to: '/autonomous-research', icon: Bot },
      { label: 'Research Projects', to: '/autonomous-research/projects', icon: FolderKanban },
      { label: 'Objective Builder', to: '/autonomous-research/new', icon: Sparkles },
      { label: 'Approval Inbox', to: '/autonomous-research/approvals', icon: ClipboardCheck },
    ],
  },
  {
    title: 'Intelligence Modules',
    items: [
      { label: 'Competitors', to: '/competitors', icon: Compass },
      { label: 'Product Intelligence', to: '/products', icon: Package },
      { label: 'Price Intelligence', to: '/pricing', icon: DollarSign },
      { label: 'Review Intelligence', to: '/reviews', icon: MessageSquareText },
      { label: 'Market Opportunities', to: '/opportunities', icon: Lightbulb },
      { label: 'Global Markets', to: '/markets', icon: Globe },
      { label: 'AI Insights', to: '/insights', icon: Sparkles },
    ],
  },
  {
    title: 'Strategy & Reports',
    items: [
      { label: 'Strategic Center', to: '/strategy', icon: Target },
      { label: 'Recommendations', to: '/recommendations', icon: ListChecks },
      { label: 'Executive Reports', to: '/reports', icon: FileText },
      { label: 'Strategy Simulation', to: '/simulations', icon: SlidersHorizontal },
    ],
  },
  {
    title: 'Predictive Intelligence',
    items: [
      { label: 'Forecasting Overview', to: '/forecasting', icon: LineChart },
      { label: 'Price Forecasting', to: '/forecasting/prices', icon: TrendingUp },
      { label: 'Competitor Trends', to: '/forecasting/competitors', icon: Compass },
      { label: 'Discounts & Availability', to: '/forecasting/discounts', icon: Percent },
      { label: 'Anomaly Center', to: '/forecasting/anomalies', icon: ShieldAlert },
      { label: 'Model Performance', to: '/forecasting/models', icon: BarChart3 },
    ],
  },
  {
    title: 'Monitoring & Alerts',
    items: [
      { label: 'Monitoring Center', to: '/monitoring', icon: Radio },
      { label: 'Change Intelligence', to: '/changes', icon: GitCommitHorizontal },
      { label: 'Alert Center', to: '/alerts', icon: BellRing },
    ],
  },
  {
    title: 'Administration',
    items: [
      { label: 'Settings', to: '/settings', icon: Settings },
      { label: 'Notifications', to: '/settings/notifications', icon: Bell },
    ],
  },
]

function getRouteLabel(pathname: string): string {
  if (pathname.startsWith('/autonomous-research/approvals/')) {
    return 'Approval Details'
  }
  if (pathname.startsWith('/autonomous-research/projects/')) {
    return 'Project Details'
  }
  if (pathname.startsWith('/autonomous-research/') && pathname !== '/autonomous-research/new' && pathname !== '/autonomous-research/projects' && pathname !== '/autonomous-research/approvals') {
    return 'Autonomous Execution Workspace'
  }
  if (pathname.startsWith('/connectors/')) {
    return 'Connector Details'
  }
  if (pathname.startsWith('/monitoring/')) {
    return 'Monitoring Details'
  }
  if (pathname.startsWith('/reports/')) {
    return 'Executive Report Brief'
  }
  for (const group of NAV_GROUPS) {
    const match = group.items.find((item) => item.to === pathname)
    if (match) {
      return match.label
    }
  }
  return 'Observatory'
}

function SidebarNav() {
  const { isCollapsed, setMobileOpen } = useSidebar()
  const { user, organizations, activeOrganizationId, setActiveOrganizationId, logout } = useAuth()

  return (
    <Sidebar>
      <div className="flex h-14 items-center gap-2.5 border-b border-border px-4">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-blue-500/30 bg-[#162033] text-blue-400">
          <Radar className="h-4 w-4" aria-hidden="true" />
        </div>
        {!isCollapsed && (
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold tracking-tight text-slate-100">
              CompeteX AI
            </p>
            <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
              Enterprise Intel
            </p>
          </div>
        )}
      </div>

      {!isCollapsed && organizations.length > 0 && (
        <div className="border-b border-border px-3 py-3">
          <p className="mb-1.5 flex items-center gap-1.5 px-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            <Building2 className="h-3 w-3" aria-hidden="true" />
            Organization
          </p>
          <Select
            value={activeOrganizationId ?? organizations[0].id}
            onValueChange={setActiveOrganizationId}
          >
            <SelectTrigger aria-label="Select active organization">
              <SelectValue placeholder="Select organization" />
            </SelectTrigger>
            <SelectContent>
              {organizations.map((org) => (
                <SelectItem key={org.id} value={org.id}>
                  {org.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      )}

      <SidebarContent>
        {NAV_GROUPS.map((group) => (
          <div key={group.title} className="space-y-1">
            {!isCollapsed && (
              <p className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                {group.title}
              </p>
            )}
            <nav className="space-y-0.5" aria-label={group.title}>
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === '/'}
                    onClick={() => setMobileOpen(false)}
                    title={isCollapsed ? item.label : undefined}
                    className={({ isActive }) =>
                      cn(
                        'flex items-center gap-2.5 rounded-md px-2.5 py-2 text-xs font-medium transition-colors',
                        isActive
                          ? 'bg-blue-500/15 text-blue-300 border border-blue-500/25'
                          : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100 border border-transparent',
                        isCollapsed && 'justify-center px-2',
                      )
                    }
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    {!isCollapsed && <span className="truncate">{item.label}</span>}
                  </NavLink>
                )
              })}
            </nav>
          </div>
        ))}
      </SidebarContent>

      <div className="border-t border-border p-3">
        <div
          className={cn(
            'flex items-center gap-2.5',
            isCollapsed ? 'justify-center' : 'justify-between',
          )}
        >
          {!isCollapsed && user && (
            <div className="min-w-0">
              <p className="truncate text-xs font-medium text-slate-200">{user.full_name}</p>
              <p className="truncate font-mono text-[11px] text-slate-400">{user.email}</p>
            </div>
          )}
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={logout}
            aria-label="Sign out"
            title="Sign out"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
      </div>
    </Sidebar>
  )
}

function TopTelemetryBar() {
  const location = useLocation()
  const { activeOrganization } = useAuth()
  const apiHealth = useApiHealth()
  const dbHealth = useDatabaseHealth()
  const redisHealth = useRedisHealth()

  const allHealthy =
    apiHealth.data?.status === 'healthy' &&
    dbHealth.data?.status === 'healthy' &&
    redisHealth.data?.status === 'healthy'

  const anyError = apiHealth.isError || dbHealth.isError || redisHealth.isError

  return (
    <header className="flex h-14 items-center justify-between gap-2 border-b border-border bg-[#0d1422]/85 px-3 sm:px-6">
      <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        <SidebarTrigger />
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <span className="hidden truncate sm:inline">
              {activeOrganization?.name ?? 'Workspace'}
            </span>
            <span className="hidden sm:inline" aria-hidden="true">
              /
            </span>
            <span className="truncate font-medium text-slate-200">
              {getRouteLabel(location.pathname)}
            </span>
          </div>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <div
          className={cn(
            'flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-1 font-mono text-[11px] sm:gap-2 sm:px-2.5',
            anyError
              ? 'border-red-500/30 bg-red-500/10 text-red-300'
              : allHealthy
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : 'border-border bg-[#111a2b] text-slate-300',
          )}
        >
          <Activity className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="sm:hidden">
            {anyError ? 'Degraded' : allHealthy ? 'Online' : 'Checking'}
          </span>
          <span className="hidden sm:inline">
            {anyError
              ? 'Service Degraded'
              : allHealthy
                ? 'Core Systems Online'
                : 'Checking Telemetry'}
          </span>
        </div>
      </div>
    </header>
  )
}

export function AppLayout() {
  const location = useLocation()
  return (
    <SidebarProvider>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-blue-600 focus:px-3 focus:py-2 focus:text-xs focus:font-medium focus:text-white"
      >
        Skip to main content
      </a>
      <div className="flex min-h-screen w-full bg-background text-foreground">
        <SidebarNav />
        <div className="flex min-w-0 flex-1 flex-col">
          <NetworkStatusBanner />
          <TopTelemetryBar />
          <main id="main-content" className="flex-1 px-4 py-6 sm:px-6 lg:px-8" tabIndex={-1}>
            <div className="mx-auto max-w-7xl space-y-6">
              <ErrorBoundary scope="route" resetKey={location.pathname}>
                <Suspense fallback={<LoadingState label="Loading workspace module..." />}>
                  <Outlet />
                </Suspense>
              </ErrorBoundary>
            </div>
          </main>
        </div>
      </div>
    </SidebarProvider>
  )
}
