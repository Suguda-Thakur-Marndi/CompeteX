import { useState } from 'react'
import type { FormEvent } from 'react'
import {
  AlertTriangle,
  Download,
  ExternalLink,
  Globe,
  Newspaper,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  Square,
} from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/hooks/useAuth'
import {
  useCancelExternalResearchJob,
  useCreateExternalResearchJob,
  useExternalProviderStatus,
  useExternalResearchJobDetail,
  useExternalResearchJobs,
  useProbeExternalProvider,
  useRetryExternalResearchJob,
} from '@/hooks/useExternalIntelligence'
import { externalIntelligenceService } from '@/services/externalIntelligenceService'
import { cn, formatTimestamp } from '@/lib/utils'
import type {
  CitedStatement,
  ExternalProviderSnapshot,
  ExternalProviderStatus,
} from '@/types/externalIntelligence'

const PROVIDER_LABELS: Record<string, string> = {
  gemini: 'Google Gemini',
  tavily: 'Tavily Search',
  firecrawl: 'Firecrawl Crawl',
  serpapi: 'SerpApi Organic',
  newsapi: 'NewsAPI',
}

function statusPillClasses(status: ExternalProviderStatus | string): string {
  switch (status) {
    case 'available':
    case 'completed':
      return 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
    case 'configured':
    case 'running':
    case 'queued':
      return 'border-blue-500/30 bg-blue-500/10 text-blue-300'
    case 'partial_success':
    case 'rate_limited':
      return 'border-amber-500/30 bg-amber-500/10 text-amber-300'
    case 'not_configured':
      return 'border-slate-500/30 bg-slate-500/10 text-slate-300'
    case 'unauthorized':
    case 'unavailable':
    case 'failed':
      return 'border-red-500/30 bg-red-500/10 text-red-300'
    default:
      return 'border-border bg-[#111a2b] text-slate-300'
  }
}

function StatementList({ items, title }: { items?: CitedStatement[]; title: string }) {
  if (!items || items.length === 0) return null
  return (
    <div className="space-y-2">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">{title}</h4>
      <ul className="space-y-2">
        {items.map((item, idx) => (
          <li
            key={`${title}-${idx}`}
            className="rounded-md border border-border bg-[#0d1422]/70 p-2.5 text-xs text-slate-200"
          >
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <span className="rounded border border-border bg-[#111a2b] px-1.5 py-0.5 font-mono text-[10px] uppercase text-slate-300">
                {item.classification}
              </span>
            </div>
            <p className="leading-relaxed">{item.claim}</p>
            {item.source_urls && item.source_urls.length > 0 && (
              <div className="mt-1.5 flex flex-wrap gap-2">
                {item.source_urls.map((url) => (
                  <a
                    key={url}
                    href={url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-mono text-[11px] text-blue-400 hover:underline"
                  >
                    <ExternalLink className="h-3 w-3" aria-hidden="true" />
                    source
                  </a>
                ))}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

export function ExternalIntelligencePanel() {
  const { activeOrganization } = useAuth()
  const orgId = activeOrganization?.id
  const canWrite = activeOrganization ? activeOrganization.role !== 'viewer' : false

  const providersQuery = useExternalProviderStatus()
  const probeMutation = useProbeExternalProvider()
  const jobsQuery = useExternalResearchJobs(orgId)
  const createMutation = useCreateExternalResearchJob()
  const cancelMutation = useCancelExternalResearchJob()
  const retryMutation = useRetryExternalResearchJob()

  const [companyName, setCompanyName] = useState('')
  const [industry, setIndustry] = useState('')
  const [competitorNamesRaw, setCompetitorNamesRaw] = useState('')
  const [competitorUrlsRaw, setCompetitorUrlsRaw] = useState('')
  const [objective, setObjective] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)

  const jobs = jobsQuery.data ?? []
  const effectiveJobId = selectedJobId ?? jobs[0]?.id ?? null
  const detailQuery = useExternalResearchJobDetail(effectiveJobId)
  const providers: ExternalProviderSnapshot[] = providersQuery.data ?? []
  const detail = detailQuery.data

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    if (!orgId) return
    if (!companyName.trim() || !industry.trim() || objective.trim().length < 5) {
      setFormError('Enter a company name, industry, and research objective (at least 5 characters).')
      return
    }
    setFormError(null)
    const competitorNames = competitorNamesRaw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    const competitorUrls = competitorUrlsRaw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)

    createMutation.mutate(
      {
        organization_id: orgId,
        company_name: companyName.trim(),
        industry: industry.trim(),
        objective: objective.trim(),
        competitor_names: competitorNames,
        competitor_urls: competitorUrls,
      },
      {
        onSuccess: (created) => {
          setSelectedJobId(created.id)
          setCompanyName('')
          setIndustry('')
          setCompetitorNamesRaw('')
          setCompetitorUrlsRaw('')
          setObjective('')
        },
        onError: (err) => {
          setFormError(err instanceof Error ? err.message : 'Unable to start intelligence job.')
        },
      },
    )
  }

  return (
    <section className="space-y-4" aria-labelledby="external-intel-heading">
      <div className="space-y-1">
        <h2 id="external-intel-heading" className="text-lg font-semibold tracking-tight text-slate-100">
          External Intelligence Providers (5-API Engine)
        </h2>
        <p className="text-xs text-slate-400">
          Live status for Gemini, Tavily, Firecrawl, SerpApi, and NewsAPI. Credentials remain strictly server-side.
        </p>
      </div>

      {/* 1. Provider Status Strip */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {providersQuery.isLoading ? (
          <div className="sm:col-span-2 lg:col-span-5">
            <LoadingState label="Checking provider status..." />
          </div>
        ) : providersQuery.isError ? (
          <div className="sm:col-span-2 lg:col-span-5">
            <ErrorBanner message="Unable to load external provider statuses." />
          </div>
        ) : (
          providers.map((p) => (
            <Card key={p.provider} className="border-border bg-[#0f172a]/70">
              <CardHeader className="space-y-1.5 p-3.5 pb-2">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="truncate text-xs font-semibold text-slate-100">
                    {PROVIDER_LABELS[p.provider] ?? p.provider}
                  </CardTitle>
                  <span
                    className={cn(
                      'shrink-0 rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase',
                      statusPillClasses(p.status),
                    )}
                  >
                    {p.status.replace('_', ' ')}
                  </span>
                </div>
                <CardDescription className="line-clamp-2 text-[11px] leading-snug text-slate-400">
                  {p.message}
                </CardDescription>
              </CardHeader>
              <CardContent className="flex items-center justify-between p-3.5 pt-1 text-[10px] text-slate-400">
                <span className="font-mono">
                  {p.latency_ms !== null ? `${p.latency_ms} ms` : `${p.requests_total} req`}
                </span>
                {canWrite && p.configured && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-6 px-2 text-[10px]"
                    disabled={probeMutation.isPending}
                    onClick={() => probeMutation.mutate({ provider: p.provider, live: true })}
                  >
                    Probe
                  </Button>
                )}
              </CardContent>
            </Card>
          ))
        )}
      </div>

      {/* 2. Launch Form & Job History */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="border-border bg-[#0f172a]/70 lg:col-span-5">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <Sparkles className="h-4 w-4 text-blue-400" aria-hidden="true" />
              Run Unified Competitor Intelligence
            </CardTitle>
            <CardDescription className="text-xs">
              Concurrently runs discovery, website extraction, news monitoring, and grounded Gemini synthesis.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-3">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="ext-company">Company Name</Label>
                  <Input
                    id="ext-company"
                    value={companyName}
                    onChange={(e) => setCompanyName(e.target.value)}
                    placeholder="e.g., Acme Analytics"
                    disabled={!canWrite}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="ext-industry">Industry</Label>
                  <Input
                    id="ext-industry"
                    value={industry}
                    onChange={(e) => setIndustry(e.target.value)}
                    placeholder="e.g., Retail Pricing SaaS"
                    disabled={!canWrite}
                  />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="ext-competitors">Competitors (comma-separated, optional)</Label>
                <Input
                  id="ext-competitors"
                  value={competitorNamesRaw}
                  onChange={(e) => setCompetitorNamesRaw(e.target.value)}
                  placeholder="e.g., Competitor A, Competitor B"
                  disabled={!canWrite}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="ext-urls">Competitor Websites (comma-separated URLs, optional)</Label>
                <Input
                  id="ext-urls"
                  value={competitorUrlsRaw}
                  onChange={(e) => setCompetitorUrlsRaw(e.target.value)}
                  placeholder="https://example.com"
                  disabled={!canWrite}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="ext-objective">Research Objective</Label>
                <Textarea
                  id="ext-objective"
                  value={objective}
                  onChange={(e) => setObjective(e.target.value)}
                  placeholder="Compare pricing tiers, product features, search visibility, and recent announcements."
                  rows={3}
                  disabled={!canWrite}
                />
              </div>
              {formError && <ErrorBanner message={formError} />}
              <Button
                type="submit"
                className="w-full"
                disabled={!canWrite || !orgId || createMutation.isPending}
              >
                <Play className="mr-2 h-4 w-4" aria-hidden="true" />
                {createMutation.isPending ? 'Launching...' : 'Launch 5-API Intelligence Run'}
              </Button>
              {!canWrite && (
                <p className="text-[11px] text-slate-400">
                  Viewer role has read-only access to intelligence runs.
                </p>
              )}
            </form>
          </CardContent>
        </Card>

        <Card className="border-border bg-[#0f172a]/70 lg:col-span-7">
          <CardHeader>
            <CardTitle className="text-sm">Recent Intelligence Runs</CardTitle>
            <CardDescription className="text-xs">
              Select a run to inspect source-cited findings, warnings, news, and exports.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {jobsQuery.isLoading ? (
              <LoadingState label="Loading intelligence runs..." />
            ) : jobsQuery.isError ? (
              <ErrorBanner message="Unable to load external intelligence jobs." />
            ) : jobs.length === 0 ? (
              <EmptyState
                icon={Globe}
                title="No 5-API intelligence runs yet"
                description="Launch a unified competitor intelligence run to inspect provider coverage and source-attributed findings."
              />
            ) : (
              <ul className="space-y-2">
                {jobs.map((job) => (
                  <li key={job.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedJobId(job.id)}
                      className={cn(
                        'w-full rounded-md border p-3 text-left transition-colors',
                        effectiveJobId === job.id
                          ? 'border-blue-500/60 bg-blue-500/10'
                          : 'border-border bg-[#0d1422]/60 hover:border-slate-600',
                      )}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium text-slate-100">
                          {job.company_name}{' '}
                          <span className="text-xs font-normal text-slate-400">· {job.industry}</span>
                        </span>
                        <span
                          className={cn(
                            'rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase',
                            statusPillClasses(job.status),
                          )}
                        >
                          {job.status.replace('_', ' ')} ({job.progress_pct}%)
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-1 text-xs text-slate-400">{job.objective}</p>
                      <p className="mt-1 font-mono text-[10px] text-slate-500">
                        Stage: {job.current_stage} · Last update: {formatTimestamp(job.updated_at)}
                        {job.missing_providers.length > 0
                          ? ` · Missing: ${job.missing_providers.join(', ')}`
                          : ''}
                      </p>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      {/* 3. Selected Job Detail */}
      {detail && (
        <Card className="border-border bg-[#0f172a]/70">
          <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="space-y-1">
              <CardTitle className="text-base text-slate-100">
                {detail.company_name} — Intelligence Brief
              </CardTitle>
              <CardDescription className="text-xs">
                Industry: {detail.industry} · Last research:{' '}
                {detail.completed_at ? formatTimestamp(detail.completed_at) : detail.current_stage}
              </CardDescription>
            </div>
            <div className="flex flex-wrap gap-2">
              {canWrite && (detail.status === 'queued' || detail.status === 'running') && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={cancelMutation.isPending}
                  onClick={() => cancelMutation.mutate(detail.id)}
                >
                  <Square className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  Cancel
                </Button>
              )}
              {canWrite &&
                (detail.status === 'failed' ||
                  detail.status === 'partial_success' ||
                  detail.status === 'cancelled') && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={retryMutation.isPending}
                    onClick={() => retryMutation.mutate(detail.id)}
                  >
                    <RefreshCw className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                    Retry
                  </Button>
                )}
              {(['json', 'markdown', 'pdf'] as const).map((fmt) => (
                <a
                  key={fmt}
                  href={externalIntelligenceService.getExportUrl(detail.id, fmt)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-[#111a2b] px-2.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  {fmt.toUpperCase()}
                </a>
              ))}
            </div>
          </CardHeader>
          <CardContent className="space-y-5">
            {(detail.missing_providers.length > 0 || detail.warnings.length > 0) && (
              <div className="rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                <div className="mb-1 flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
                  Missing Provider / Data Quality Warnings
                </div>
                {detail.missing_providers.length > 0 && (
                  <p>Unavailable or unconfigured: {detail.missing_providers.join(', ')}</p>
                )}
                {detail.warnings.map((w, idx) => (
                  <p key={idx} className="mt-0.5 text-amber-100/90">
                    • {w}
                  </p>
                ))}
              </div>
            )}

            <div className="space-y-1.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                Executive Summary
              </h3>
              <p className="text-sm leading-relaxed text-slate-200">
                {detail.analysis.executive_summary || 'Waiting for research completion...'}
              </p>
            </div>

            {detail.analysis.competitor_profiles && detail.analysis.competitor_profiles.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                  Competitor Overview
                </h3>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {detail.analysis.competitor_profiles.map((prof) => (
                    <div
                      key={prof.name}
                      className="space-y-1.5 rounded-md border border-border bg-[#0d1422]/70 p-3 text-xs"
                    >
                      <p className="font-semibold text-slate-100">{prof.name}</p>
                      <p className="text-slate-300">{prof.summary}</p>
                      {prof.pricing_notes && (
                        <p className="text-slate-400">Pricing: {prof.pricing_notes}</p>
                      )}
                      {prof.product_features && prof.product_features.length > 0 && (
                        <p className="text-slate-400">
                          Features: {prof.product_features.join(', ')}
                        </p>
                      )}
                      {prof.source_urls && prof.source_urls.length > 0 && (
                        <div className="flex flex-wrap gap-2 pt-1">
                          {prof.source_urls.map((url) => (
                            <a
                              key={url}
                              href={url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 font-mono text-[10px] text-blue-400 hover:underline"
                            >
                              <ExternalLink className="h-3 w-3" aria-hidden="true" />
                              citation
                            </a>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <StatementList
              items={detail.analysis.feature_comparison_notes}
              title="Website & Product Findings"
            />

            {(() => {
              const serpRows = detail.sources.filter((s) => s.provider_name === 'serpapi')
              if (serpRows.length === 0) return null
              return (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                      Search Visibility Observations
                    </h3>
                    <span className="font-mono text-[10px] text-slate-400">
                      Single-point snapshots (not historical trend)
                    </span>
                  </div>
                  <div className="overflow-x-auto rounded-md border border-border">
                    <table className="w-full min-w-[520px] text-left text-xs">
                      <thead className="border-b border-border bg-[#0d1422] text-[10px] uppercase text-slate-400">
                        <tr>
                          <th className="px-3 py-2">Rank</th>
                          <th className="px-3 py-2">Query</th>
                          <th className="px-3 py-2">Result</th>
                          <th className="px-3 py-2">Collected</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/70">
                        {serpRows.map((s) => (
                          <tr key={s.id} className="bg-[#0f172a]/50">
                            <td className="px-3 py-2 font-mono text-slate-300">
                              {s.rank_position !== null ? `#${s.rank_position}` : '—'}
                            </td>
                            <td className="px-3 py-2 text-slate-300">{s.search_query ?? '—'}</td>
                            <td className="px-3 py-2">
                              <a
                                href={s.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-blue-400 hover:underline"
                              >
                                {s.title}
                              </a>
                            </td>
                            <td className="px-3 py-2 font-mono text-[10px] text-slate-500">
                              {formatTimestamp(s.collected_at)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )
            })()}

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <StatementList items={detail.analysis.swot?.strengths} title="SWOT · Strengths" />
              <StatementList items={detail.analysis.swot?.weaknesses} title="SWOT · Weaknesses" />
              <StatementList
                items={detail.analysis.swot?.opportunities}
                title="SWOT · Opportunities"
              />
              <StatementList items={detail.analysis.swot?.threats} title="SWOT · Threats" />
            </div>

            <StatementList
              items={detail.analysis.market_positioning}
              title="Market Positioning"
            />
            <StatementList
              items={detail.analysis.strategic_recommendations}
              title="Strategic Recommendations"
            />

            {detail.analysis.news_summaries && detail.analysis.news_summaries.length > 0 && (
              <div className="space-y-2">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">
                  <Newspaper className="h-3.5 w-3.5" aria-hidden="true" />
                  News & Announcements
                </h3>
                <ul className="space-y-2">
                  {detail.analysis.news_summaries.map((n) => (
                    <li
                      key={n.url}
                      className="rounded-md border border-border bg-[#0d1422]/70 p-2.5 text-xs"
                    >
                      <a
                        href={n.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-medium text-blue-400 hover:underline"
                      >
                        {n.title}
                      </a>
                      <p className="mt-1 text-slate-300">{n.short_summary}</p>
                      <p className="mt-1 font-mono text-[10px] text-slate-500">
                        Published: {n.published_at ? formatTimestamp(n.published_at) : 'unknown'} ·
                        Collected: {formatTimestamp(n.collected_at)}
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="space-y-2">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">
                <Search className="h-3.5 w-3.5" aria-hidden="true" />
                Attributed Sources ({detail.sources.length})
              </h3>
              {detail.sources.length === 0 ? (
                <p className="text-xs text-slate-400">No external sources collected for this run.</p>
              ) : (
                <div className="overflow-x-auto rounded-md border border-border">
                  <table className="w-full min-w-[600px] text-left text-xs">
                    <thead className="border-b border-border bg-[#0d1422] text-[10px] uppercase text-slate-400">
                      <tr>
                        <th className="px-3 py-2">Provider</th>
                        <th className="px-3 py-2">Source</th>
                        <th className="px-3 py-2">Rank / Type</th>
                        <th className="px-3 py-2">Published / Collected</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/70">
                      {detail.sources.map((src) => (
                        <tr key={src.id} className="bg-[#0f172a]/50">
                          <td className="px-3 py-2 font-mono text-[11px] uppercase text-slate-300">
                            {src.provider_name}
                          </td>
                          <td className="px-3 py-2">
                            <a
                              href={src.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-blue-400 hover:underline"
                            >
                              {src.title}
                            </a>
                            {src.snippet && (
                              <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-400">
                                {src.snippet}
                              </p>
                            )}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-slate-400">
                            {src.rank_position !== null
                              ? `#${src.rank_position} snapshot`
                              : src.source_type}
                          </td>
                          <td className="px-3 py-2 font-mono text-[10px] text-slate-500">
                            <div>Pub: {src.published_at ? formatTimestamp(src.published_at) : '—'}</div>
                            <div>Col: {formatTimestamp(src.collected_at)}</div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}
    </section>
  )
}
