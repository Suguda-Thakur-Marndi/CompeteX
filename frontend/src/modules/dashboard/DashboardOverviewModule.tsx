import { Link } from 'react-router-dom'
import {
  Activity,
  ArrowRight,
  Database,
  FlaskConical,
  Globe,
  Layers,
  Package,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState } from '@/components/EmptyState'
import { StatCard } from '@/components/StatCard'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { HealthBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useAuth } from '@/hooks/useAuth'
import { useCollectionJobs, useProducts, useSources } from '@/hooks/useCollections'
import { useApiHealth, useDatabaseHealth, useRedisHealth } from '@/hooks/useHealth'
import { useMarkets } from '@/hooks/useMarkets'
import { useProjects } from '@/hooks/useProjects'

export function DashboardOverviewModule() {
  const { activeOrganization } = useAuth()
  const projectsQuery = useProjects(activeOrganization?.id)
  const marketsQuery = useMarkets()
  const sourcesQuery = useSources()
  const jobsQuery = useCollectionJobs(activeOrganization?.id)
  const productsQuery = useProducts({ organizationId: activeOrganization?.id })
  const apiHealth = useApiHealth()
  const dbHealth = useDatabaseHealth()
  const redisHealth = useRedisHealth()

  if (projectsQuery.isLoading || marketsQuery.isLoading) {
    return <LoadingState label="Loading observatory overview..." />
  }

  if (projectsQuery.isError || marketsQuery.isError) {
    const errorMessage =
      projectsQuery.error?.message || marketsQuery.error?.message || 'Failed to load workspace data'
    return (
      <ErrorBanner
        message={errorMessage}
        onRetry={() => {
          void projectsQuery.refetch()
          void marketsQuery.refetch()
        }}
      />
    )
  }

  const projects = projectsQuery.data ?? []
  const markets = marketsQuery.data ?? []
  const sources = sourcesQuery.data ?? []
  const jobs = jobsQuery.data ?? []
  const products = productsQuery.data ?? []
  const activeMarketsCount = markets.filter((m) => m.is_active).length

  const statusBreakdown = [
    { status: 'Draft', count: projects.filter((p) => p.status === 'draft').length },
    { status: 'Configured', count: projects.filter((p) => p.status === 'configured').length },
    { status: 'Archived', count: projects.filter((p) => p.status === 'archived').length },
  ]

  const allServicesUp =
    apiHealth.data?.status === 'healthy' &&
    dbHealth.data?.status === 'healthy' &&
    redisHealth.data?.status === 'healthy'

  const pipelineModules = [
    {
      name: 'Data Sources',
      route: '/sources',
      status: sources.length > 0 ? `${sources.length} Active` : 'Unconfigured',
      detail: `${sources.length} registered connector${sources.length === 1 ? '' : 's'} ready for acquisition.`,
    },
    {
      name: 'Product Intelligence',
      route: '/products',
      status: products.length > 0 ? `${products.length} Collected` : 'Not Collected',
      detail:
        products.length > 0
          ? `${products.length} normalized product records stored.`
          : 'No SKU catalog data collected yet.',
    },
    {
      name: 'Price Intelligence',
      route: '/pricing',
      status: jobs.some((j) => j.prices_recorded > 0) ? 'Active' : 'Not Collected',
      detail: 'Regional price observations preserving original source currency.',
    },
    {
      name: 'Competitor Discovery',
      route: '/competitors',
      status: 'Phase 3+',
      detail: 'Autonomous AI competitor discovery belongs to later phases.',
    },
    {
      name: 'Review Intelligence',
      route: '/reviews',
      status: 'Phase 3+',
      detail: 'Customer review sentiment analysis belongs to later phases.',
    },
    {
      name: 'AI Insights',
      route: '/insights',
      status: 'Phase 3+',
      detail: 'Autonomous market intelligence synthesis belongs to later phases.',
    },
  ]

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Research Projects"
          value={projects.length}
          hint={
            activeOrganization
              ? `Scoped to ${activeOrganization.name}`
              : 'Across your workspaces'
          }
          icon={FlaskConical}
        />
        <StatCard
          label="Collected Products"
          value={products.length}
          hint={`${jobs.length} collection job${jobs.length === 1 ? '' : 's'} recorded`}
          icon={Package}
        />
        <StatCard
          label="Configured Markets"
          value={markets.length}
          hint={`${activeMarketsCount} active target market${activeMarketsCount === 1 ? '' : 's'}`}
          icon={Globe}
        />
        <StatCard
          label="Core Infrastructure"
          value={allServicesUp ? 'Online' : 'Degraded'}
          hint={`${sources.length} source${sources.length === 1 ? '' : 's'} · PostgreSQL · Redis`}
          icon={Activity}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between gap-4">
            <div>
              <CardTitle>Research Project Distribution</CardTitle>
              <CardDescription>
                Live breakdown of persisted research projects by lifecycle stage
              </CardDescription>
            </div>
            <Button asChild variant="outline" size="sm">
              <Link to="/research">
                Manage Projects
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </Button>
          </CardHeader>
          <CardContent>
            {projects.length === 0 ? (
              <EmptyState
                icon={FlaskConical}
                title="No research projects created yet"
                description="Create your first competitor research project or initiate a collection job in the Research Workspace."
                action={
                  <Button asChild size="sm">
                    <Link to="/research">Open Research Workspace</Link>
                  </Button>
                }
              />
            ) : (
              <div className="h-64 w-full pt-2">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={statusBreakdown} margin={{ top: 8, right: 16, left: -12, bottom: 0 }}>
                    <CartesianGrid stroke="#1f2d45" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="status"
                      stroke="#94a3b8"
                      fontSize={12}
                      tickLine={false}
                      axisLine={false}
                    />
                    <YAxis
                      allowDecimals={false}
                      stroke="#94a3b8"
                      fontSize={12}
                      tickLine={false}
                      axisLine={false}
                    />
                    <Tooltip
                      cursor={{ fill: 'rgba(59, 130, 246, 0.08)' }}
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #1f2d45',
                        borderRadius: '6px',
                        color: '#f1f5f9',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="count" name="Projects" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>System Diagnostics</CardTitle>
            <CardDescription>Live readiness of foundational backend services</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex items-center justify-between rounded-md border border-border bg-[#0d1524] px-3.5 py-2.5">
              <div>
                <p className="text-xs font-medium text-slate-200">FastAPI Service</p>
                <p className="font-mono text-[11px] text-slate-400">GET /api/v1/health</p>
              </div>
              <HealthBadge
                status={
                  apiHealth.isLoading
                    ? 'checking'
                    : apiHealth.data?.status === 'healthy'
                      ? 'healthy'
                      : 'unhealthy'
                }
              />
            </div>

            <div className="flex items-center justify-between rounded-md border border-border bg-[#0d1524] px-3.5 py-2.5">
              <div>
                <p className="text-xs font-medium text-slate-200">PostgreSQL</p>
                <p className="font-mono text-[11px] text-slate-400">GET /api/v1/health/database</p>
              </div>
              <HealthBadge
                status={
                  dbHealth.isLoading
                    ? 'checking'
                    : dbHealth.data?.status === 'healthy'
                      ? 'healthy'
                      : 'unhealthy'
                }
                latencyMs={dbHealth.data?.latency_ms}
              />
            </div>

            <div className="flex items-center justify-between rounded-md border border-border bg-[#0d1524] px-3.5 py-2.5">
              <div>
                <p className="text-xs font-medium text-slate-200">Redis</p>
                <p className="font-mono text-[11px] text-slate-400">GET /api/v1/health/redis</p>
              </div>
              <HealthBadge
                status={
                  redisHealth.isLoading
                    ? 'checking'
                    : redisHealth.data?.status === 'healthy'
                      ? 'healthy'
                      : 'unhealthy'
                }
                latencyMs={redisHealth.data?.latency_ms}
              />
            </div>

            <div className="grid grid-cols-2 gap-2 pt-1">
              <Button asChild variant="secondary" size="sm">
                <Link to="/sources">
                  <Database className="h-3.5 w-3.5" aria-hidden="true" />
                  Sources
                </Link>
              </Button>
              <Button asChild variant="secondary" size="sm">
                <Link to="/markets">Markets</Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-blue-400" aria-hidden="true" />
            <CardTitle>Intelligence Acquisition Status</CardTitle>
          </div>
          <CardDescription>
            Phase 2 supports data sources, collection jobs, product extraction, and historical price
            observations.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {pipelineModules.map((mod) => (
              <Link
                key={mod.route}
                to={mod.route}
                className="flex flex-col justify-between rounded-md border border-border bg-[#0d1524] p-4 transition-colors hover:border-slate-600"
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-slate-100">{mod.name}</span>
                    <span className="rounded border border-slate-700 bg-slate-800/80 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                      {mod.status}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 leading-relaxed">{mod.detail}</p>
                </div>
              </Link>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
