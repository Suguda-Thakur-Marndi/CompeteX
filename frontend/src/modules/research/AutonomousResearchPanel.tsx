import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ExternalLink,
  GitCompare,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Square,
} from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { QAStatusBadge, ResearchExecutionStatusBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  useAgentActivity,
  useAgentExecutionDetail,
  useAgentExecutions,
  useAgentResearchStream,
  useCancelAgentResearch,
  useResumeAgentResearch,
  useStartAgentResearch,
} from '@/hooks/useAgentResearch'
import { useAuth } from '@/hooks/useAuth'
import { useProducts } from '@/hooks/useCollections'
import { useMarkets } from '@/hooks/useMarkets'
import { useProjects } from '@/hooks/useProjects'
import { formatTimestamp } from '@/lib/utils'
import type { AgentRunStatus, ResearchDepth } from '@/types/agentResearch'

function getAgentBadgeVariant(
  status: AgentRunStatus,
): 'muted' | 'default' | 'success' | 'warning' | 'danger' {
  if (status === 'completed') return 'success'
  if (status === 'partially_completed') return 'warning'
  if (status === 'failed') return 'danger'
  if (status === 'running') return 'default'
  return 'muted'
}

export function AutonomousResearchPanel() {
  const { activeOrganization } = useAuth()
  const [searchParams] = useSearchParams()
  const urlExecutionId = searchParams.get('execution')

  const marketsQuery = useMarkets()
  const projectsQuery = useProjects(activeOrganization?.id)
  const executionsQuery = useAgentExecutions(activeOrganization?.id)

  const startResearch = useStartAgentResearch()
  const cancelResearch = useCancelAgentResearch()
  const resumeResearch = useResumeAgentResearch()

  const [objective, setObjective] = useState('')
  const [category, setCategory] = useState('')
  const [brandOrProduct, setBrandOrProduct] = useState('')
  const [selectedCountries, setSelectedCountries] = useState<string[]>(['US'])
  const [depth, setDepth] = useState<ResearchDepth>('standard')
  const [projectId, setProjectId] = useState<string>('none')
  const [targetUrlsRaw, setTargetUrlsRaw] = useState('')
  const [followUpHours, setFollowUpHours] = useState('')
  const [launchError, setLaunchError] = useState<string | null>(null)
  const [selectedExecutionId, setSelectedExecutionId] = useState<string | null>(urlExecutionId)

  const markets = useMemo(() => marketsQuery.data ?? [], [marketsQuery.data])
  const activeCountries = useMemo(() => {
    const active = markets.filter((m) => m.is_active).map((m) => m.country_code)
    return active.length > 0 ? active : ['IN', 'US', 'GB', 'DE']
  }, [markets])

  const projects = projectsQuery.data ?? []
  const executions = executionsQuery.data ?? []
  const effectiveExecutionId = selectedExecutionId || executions[0]?.id || null

  const detailQuery = useAgentExecutionDetail(effectiveExecutionId)
  const activityQuery = useAgentActivity(effectiveExecutionId)
  const detail = detailQuery.data

  const isRunning =
    detail?.status === 'pending' || detail?.status === 'queued' || detail?.status === 'running'
  useAgentResearchStream(effectiveExecutionId, Boolean(isRunning))

  const productsQuery = useProducts({
    organizationId: activeOrganization?.id,
    projectId: detail?.project_id ?? undefined,
  })

  const canMutate = activeOrganization ? activeOrganization.role !== 'viewer' : false

  const toggleCountry = (code: string) => {
    setSelectedCountries((prev) =>
      prev.includes(code)
        ? prev.length > 1
          ? prev.filter((item) => item !== code)
          : prev
        : [...prev, code],
    )
  }

  const handleStartResearch = async (event: FormEvent) => {
    event.preventDefault()
    if (!activeOrganization) return
    setLaunchError(null)

    const targetUrls = targetUrlsRaw
      .split(/[\n,]+/)
      .map((item) => item.trim())
      .filter(Boolean)

    try {
      const created = await startResearch.mutateAsync({
        organization_id: activeOrganization.id,
        project_id: projectId === 'none' ? null : projectId,
        objective,
        category: category.trim() || null,
        brand_or_product: brandOrProduct.trim() || null,
        target_countries: selectedCountries,
        research_depth: depth,
        target_urls: targetUrls,
        follow_up_interval_hours: followUpHours ? Number(followUpHours) : null,
      })
      setSelectedExecutionId(created.id)
      setObjective('')
      setTargetUrlsRaw('')
    } catch (err) {
      setLaunchError(err instanceof Error ? err.message : 'Unable to launch autonomous research')
    }
  }

  const canResume =
    detail?.status === 'failed' ||
    detail?.status === 'cancelled' ||
    detail?.status === 'partially_completed'

  const executionProducts = useMemo(() => {
    const allProducts = productsQuery.data ?? []
    if (!detail) return []
    const evidenceProductIds = new Set(
      detail.evidence_references.map((ref) => ref.product_id).filter(Boolean),
    )
    if (evidenceProductIds.size === 0) return allProducts
    return allProducts.filter((prod) => evidenceProductIds.has(prod.id))
  }, [productsQuery.data, detail])

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Bot className="h-5 w-5 text-blue-400" aria-hidden="true" />
            <div>
              <CardTitle>Autonomous AI Research Engine</CardTitle>
              <CardDescription>
                Launch bounded LangGraph multi-agent market research across authorized connectors
              </CardDescription>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleStartResearch} className="space-y-4">
            {launchError && <ErrorBanner title="Research launch failed" message={launchError} />}

            <div className="space-y-1.5">
              <Label htmlFor="agent-objective">Research Objective</Label>
              <Textarea
                id="agent-objective"
                required
                minLength={5}
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
                placeholder="e.g., Discover competing sparkling beverage brands across US and DE, compare pricing, verify GTIN matches, and identify positioning gaps."
              />
            </div>

            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
              <div className="space-y-1.5">
                <Label htmlFor="agent-category">Category</Label>
                <Input
                  id="agent-category"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  placeholder="e.g., Chocolate Spreads, Coffee"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="agent-brand">Brand or Product</Label>
                <Input
                  id="agent-brand"
                  value={brandOrProduct}
                  onChange={(e) => setBrandOrProduct(e.target.value)}
                  placeholder="e.g., Nutella, Ferrero, 3017620422003"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="agent-depth">Research Depth</Label>
                <Select value={depth} onValueChange={(val) => setDepth(val as ResearchDepth)}>
                  <SelectTrigger id="agent-depth">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="quick">Quick (up to 3 tasks)</SelectItem>
                    <SelectItem value="standard">Standard (up to 6 tasks)</SelectItem>
                    <SelectItem value="deep">Deep (up to 12 tasks)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="agent-project">Research Project (Optional)</Label>
                <Select value={projectId} onValueChange={setProjectId}>
                  <SelectTrigger id="agent-project">
                    <SelectValue placeholder="Optional project" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">Workspace Scope</SelectItem>
                    {projects.map((p) => (
                      <SelectItem key={p.id} value={p.id}>
                        {p.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-3">
              <div className="space-y-1.5">
                <Label>Target Countries</Label>
                <div className="flex flex-wrap gap-2 pt-1">
                  {activeCountries.map((code) => {
                    const selected = selectedCountries.includes(code)
                    return (
                      <button
                        key={code}
                        type="button"
                        onClick={() => toggleCountry(code)}
                        aria-pressed={selected}
                        className={`rounded-md border px-2.5 py-1 font-mono text-xs transition-colors ${
                          selected
                            ? 'border-blue-500 bg-blue-500/20 text-blue-200'
                            : 'border-border bg-[#0d1524] text-slate-400 hover:text-slate-200'
                        }`}
                      >
                        {code}
                      </button>
                    )
                  })}
                </div>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="agent-urls">Permitted Target URLs (Optional)</Label>
                <Input
                  id="agent-urls"
                  value={targetUrlsRaw}
                  onChange={(e) => setTargetUrlsRaw(e.target.value)}
                  placeholder="https://example.com/product (comma separated)"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="agent-followup">Follow-Up Schedule (Hours, Optional)</Label>
                <div className="flex gap-2">
                  <Input
                    id="agent-followup"
                    type="number"
                    min={1}
                    max={720}
                    value={followUpHours}
                    onChange={(e) => setFollowUpHours(e.target.value)}
                    placeholder="e.g., 24"
                  />
                  <Button
                    type="submit"
                    disabled={!canMutate || startResearch.isPending}
                    className="shrink-0"
                  >
                    <Play className="h-4 w-4" aria-hidden="true" />
                    {startResearch.isPending ? 'Launching...' : 'Start Research'}
                  </Button>
                </div>
              </div>
            </div>
          </form>
        </CardContent>
      </Card>

      {executionsQuery.isLoading ? (
        <LoadingState label="Loading autonomous research executions..." />
      ) : executions.length === 0 ? (
        <EmptyState
          icon={Bot}
          badge="Phase 3 Multi-Agent Engine"
          title="No autonomous research runs started yet"
          description="Submit a research objective above to plan tasks, discover competitors, extract products and pricing, validate evidence, and synthesize market intelligence."
        />
      ) : (
        <div className="space-y-6">
          <Card>
            <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <CardTitle>Research Execution Telemetry</CardTitle>
                <CardDescription>
                  Select an execution run to inspect real-time agent activity and verified outputs
                </CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Select
                  value={effectiveExecutionId ?? undefined}
                  onValueChange={setSelectedExecutionId}
                >
                  <SelectTrigger className="w-72" aria-label="Select research execution">
                    <SelectValue placeholder="Select research run" />
                  </SelectTrigger>
                  <SelectContent>
                    {executions.map((exec) => (
                      <SelectItem key={exec.id} value={exec.id}>
                        {exec.status.toUpperCase()} · {exec.objective.slice(0, 42)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>

                {isRunning && canMutate && detail && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={cancelResearch.isPending}
                    onClick={() => cancelResearch.mutate(detail.id)}
                  >
                    <Square className="h-3.5 w-3.5" aria-hidden="true" />
                    Cancel
                  </Button>
                )}

                {canResume && canMutate && detail && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={resumeResearch.isPending}
                    onClick={() => resumeResearch.mutate(detail.id)}
                  >
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    Resume
                  </Button>
                )}
              </div>
            </CardHeader>

            {detailQuery.isLoading ? (
              <CardContent>
                <LoadingState label="Loading execution details..." />
              </CardContent>
            ) : detail ? (
              <CardContent className="space-y-5">
                <div className="grid gap-3 rounded-md border border-border bg-[#0d1524] p-4 sm:grid-cols-2 lg:grid-cols-5">
                  <div>
                    <p className="text-[11px] text-slate-400">Status</p>
                    <div className="mt-1 flex items-center gap-2">
                      <ResearchExecutionStatusBadge status={detail.status} />
                      <span className="font-mono text-xs text-slate-300">
                        {detail.progress_percent}%
                      </span>
                    </div>
                  </div>
                  <div>
                    <p className="text-[11px] text-slate-400">Current Stage</p>
                    <p className="mt-1 font-mono text-xs text-blue-300">
                      {detail.current_node || 'queued'}
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] text-slate-400">Countries & Depth</p>
                    <p className="mt-1 font-mono text-xs text-slate-200">
                      {detail.target_countries.join(', ')} · {detail.research_depth}
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] text-slate-400">Tokens & Cost</p>
                    <p className="mt-1 font-mono text-xs text-slate-200 tabular-nums">
                      {detail.total_tokens.toLocaleString()} tok
                      {detail.estimated_cost_usd
                        ? ` · $${Number(detail.estimated_cost_usd).toFixed(4)}`
                        : ''}
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] text-slate-400">Verified Observations</p>
                    <p className="mt-1 font-mono text-xs text-emerald-300 tabular-nums">
                      {detail.verified_observations_count} · Reviews:{' '}
                      {detail.review_availability_status}
                    </p>
                  </div>
                </div>

                {detail.error_summary && (
                  <ErrorBanner title="Execution notice" message={detail.error_summary} />
                )}

                <div className="grid gap-6 lg:grid-cols-2">
                  <div className="space-y-3">
                    <h3 className="text-sm font-semibold text-slate-100">Agent Activity</h3>
                    {(activityQuery.data?.agent_runs ?? detail.agent_runs).length === 0 ? (
                      <p className="text-xs text-slate-400">
                        Waiting for worker to start agent pipeline...
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {(activityQuery.data?.agent_runs ?? detail.agent_runs).map((run) => (
                          <div
                            key={run.id}
                            className="rounded-md border border-border bg-[#0d1524] p-3 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-slate-100">
                                {run.agent_name}
                                {run.attempt_number > 1 ? ` (Retry #${run.attempt_number})` : ''}
                              </span>
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                                  {run.duration_ms !== null ? `${run.duration_ms} ms` : 'running'} ·{' '}
                                  {run.progress_percent}%
                                </span>
                                <Badge variant={getAgentBadgeVariant(run.status)}>
                                  {run.status}
                                </Badge>
                              </div>
                            </div>
                            {run.current_task && (
                              <p className="mt-1 text-slate-300">{run.current_task}</p>
                            )}
                            {run.error_message && (
                              <p className="mt-1 text-red-400">{run.error_message}</p>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="space-y-3">
                    <h3 className="text-sm font-semibold text-slate-100">
                      Execution Event Stream
                    </h3>
                    {(activityQuery.data?.events ?? detail.events).length === 0 ? (
                      <p className="text-xs text-slate-400">No agent events recorded yet.</p>
                    ) : (
                      <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
                        {(activityQuery.data?.events ?? detail.events).map((ev) => (
                          <div
                            key={ev.id}
                            className="rounded-md border border-border/70 bg-[#0d1524] px-3 py-2 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-mono text-[11px] text-blue-300">
                                {ev.agent_name} · {ev.event_type}
                              </span>
                              <span className="font-mono text-[10px] text-slate-500">
                                {formatTimestamp(ev.created_at)}
                              </span>
                            </div>
                            <p className="mt-0.5 text-slate-300">{ev.message}</p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </CardContent>
            ) : null}
          </Card>

          {detail && (
            <Tabs defaultValue="insights" className="space-y-4">
              <TabsList className="flex-wrap">
                <TabsTrigger value="insights">
                  Market Insights ({detail.insights.length})
                </TabsTrigger>
                <TabsTrigger value="competitors">
                  Competitors ({detail.discovered_competitors.length})
                </TabsTrigger>
                <TabsTrigger value="matches">
                  Matched Products ({detail.product_matches.length})
                </TabsTrigger>
                <TabsTrigger value="pricing">
                  Pricing ({detail.pricing_summary_payload?.snapshots?.length ?? 0})
                </TabsTrigger>
                <TabsTrigger value="reviews">
                  Reviews ({detail.review_summary_payload?.review_count ?? 0})
                </TabsTrigger>
                <TabsTrigger value="plan">Research Plan</TabsTrigger>
                <TabsTrigger value="evidence">
                  Evidence ({detail.evidence_references.length})
                </TabsTrigger>
              </TabsList>

              <TabsContent value="insights" className="space-y-4">
                {detail.insights.length === 0 ? (
                  <EmptyState
                    icon={Sparkles}
                    title="No insights published for this run yet"
                    description="Insights appear after QA and Market Analysis validate collected evidence."
                  />
                ) : (
                  <div className="grid gap-4 lg:grid-cols-2">
                    {detail.insights.map((insight) => (
                      <Card key={insight.id}>
                        <CardHeader className="pb-3">
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <Badge variant="muted" className="mb-1.5">
                                {insight.insight_type}
                              </Badge>
                              <CardTitle className="text-base">{insight.title}</CardTitle>
                            </div>
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-xs text-slate-400">
                                {(Number(insight.confidence_score) * 100).toFixed(0)}%
                              </span>
                              <QAStatusBadge status={insight.qa_status} />
                            </div>
                          </div>
                        </CardHeader>
                        <CardContent className="space-y-3 text-xs">
                          <p className="text-slate-200 leading-relaxed">{insight.summary}</p>
                          {insight.measured_facts.length > 0 && (
                            <div>
                              <p className="mb-1 font-semibold text-emerald-300">Measured Facts</p>
                              <ul className="list-disc space-y-1 pl-4 text-slate-300">
                                {insight.measured_facts.map((fact, idx) => (
                                  <li key={idx}>{fact}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {insight.interpretations.length > 0 && (
                            <div>
                              <p className="mb-1 font-semibold text-blue-300">Interpretations</p>
                              <ul className="list-disc space-y-1 pl-4 text-slate-400">
                                {insight.interpretations.map((interp, idx) => (
                                  <li key={idx}>{interp}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                )}
              </TabsContent>

              <TabsContent value="competitors">
                <Card>
                  <CardContent className="p-0">
                    {detail.discovered_competitors.length === 0 ? (
                      <div className="p-5">
                        <EmptyState
                          icon={ShieldCheck}
                          title="No competitors attributed in this run"
                          description="Competitors are only recorded when observed in verified source evidence."
                        />
                      </div>
                    ) : (
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Competitor</TableHead>
                            <TableHead>Type</TableHead>
                            <TableHead>Domain</TableHead>
                            <TableHead>Confidence</TableHead>
                            <TableHead>QA Status</TableHead>
                            <TableHead>Evidence</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {detail.discovered_competitors.map((comp) => (
                            <TableRow key={comp.id}>
                              <TableCell>
                                <p className="font-medium text-slate-100">{comp.name}</p>
                                {comp.discovery_rationale && (
                                  <p className="text-xs text-slate-400">
                                    {comp.discovery_rationale}
                                  </p>
                                )}
                              </TableCell>
                              <TableCell>
                                <Badge variant="muted">{comp.competitor_type}</Badge>
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-300">
                                {comp.domain || comp.website_url || '—'}
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                                {(Number(comp.confidence_score) * 100).toFixed(0)}%
                              </TableCell>
                              <TableCell>
                                <QAStatusBadge status={comp.qa_status} />
                              </TableCell>
                              <TableCell>
                                <a
                                  href={comp.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-xs text-blue-400 hover:text-blue-300"
                                >
                                  Source
                                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                                </a>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </CardContent>
                </Card>
              </TabsContent>

              <TabsContent value="matches" className="space-y-4">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">Cross-Competitor Product Matches</CardTitle>
                    <CardDescription>
                      Identifier-backed matches (GTIN/SKU/model) separated from name-only candidates
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="p-0">
                    {detail.product_matches.length === 0 ? (
                      <div className="p-5">
                        <EmptyState
                          icon={GitCompare}
                          title="No product match pairs evaluated"
                          description="At least two distinct products are needed to compare identifiers and specifications."
                        />
                      </div>
                    ) : (
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Product Comparison</TableHead>
                            <TableHead>Identifiers</TableHead>
                            <TableHead>Differences</TableHead>
                            <TableHead>Confidence</TableHead>
                            <TableHead>Validation / QA</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {detail.product_matches.map((match) => (
                            <TableRow key={match.id}>
                              <TableCell>
                                <p className="text-xs font-medium text-slate-100">
                                  {match.primary_product_title || match.primary_product_id}
                                </p>
                                <p className="text-xs text-slate-400">
                                  vs {match.matched_product_title || match.matched_product_id}
                                </p>
                                <p className="mt-1 text-xs text-slate-300">
                                  {match.matching_explanation}
                                </p>
                              </TableCell>
                              <TableCell className="font-mono text-xs text-blue-300">
                                {match.matched_identifiers.length > 0
                                  ? match.matched_identifiers.join(', ')
                                  : 'None'}
                              </TableCell>
                              <TableCell className="text-xs text-slate-300">
                                {match.differences.length > 0 ? match.differences.join('; ') : '—'}
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                                {(Number(match.match_confidence) * 100).toFixed(0)}%
                              </TableCell>
                              <TableCell>
                                <div className="flex flex-col gap-1">
                                  <Badge variant="muted">{match.validation_status}</Badge>
                                  <QAStatusBadge status={match.qa_status} />
                                </div>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </CardContent>
                </Card>

                {executionProducts.length > 0 && (
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-base">
                        Collected Product Comparisons ({executionProducts.length})
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="p-0">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Product</TableHead>
                            <TableHead>Brand</TableHead>
                            <TableHead>GTIN / SKU</TableHead>
                            <TableHead>Market</TableHead>
                            <TableHead>Latest Price</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {executionProducts.slice(0, 15).map((prod) => (
                            <TableRow key={prod.id}>
                              <TableCell className="font-medium text-slate-100">
                                {prod.title}
                              </TableCell>
                              <TableCell className="text-slate-300">{prod.brand || '—'}</TableCell>
                              <TableCell className="font-mono text-xs text-slate-400">
                                {prod.gtin || prod.sku || prod.external_id}
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-300">
                                {prod.market_code || '—'}
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-200">
                                {prod.latest_price
                                  ? `${Number(prod.latest_price.price_amount).toFixed(2)} ${prod.latest_price.currency_code}`
                                  : '—'}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </CardContent>
                  </Card>
                )}
              </TabsContent>

              <TabsContent value="pricing" className="space-y-4">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">Price Observations</CardTitle>
                    <CardDescription>
                      {detail.pricing_summary_payload?.summary ||
                        'Observed prices preserving original source currencies'}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="p-0">
                    {!(detail.pricing_summary_payload?.snapshots?.length ?? 0) ? (
                      <div className="p-5">
                        <EmptyState
                          icon={AlertTriangle}
                          title="No price observations recorded in this run"
                          description="Collected products did not return monetary price offers."
                        />
                      </div>
                    ) : (
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Product</TableHead>
                            <TableHead>Country</TableHead>
                            <TableHead>Latest Price</TableHead>
                            <TableHead>Range</TableHead>
                            <TableHead>Availability</TableHead>
                            <TableHead>Observed</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {(detail.pricing_summary_payload?.snapshots ?? []).map((snap, idx) => (
                            <TableRow key={`${snap.product_id}-${snap.currency_code}-${idx}`}>
                              <TableCell className="font-medium text-slate-100">
                                {snap.product_title}
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-300">
                                {snap.country_code || '—'}
                              </TableCell>
                              <TableCell className="font-mono text-xs font-semibold text-blue-300 tabular-nums">
                                {Number(snap.latest_price).toFixed(2)} {snap.currency_code}
                                {snap.is_discounted && snap.original_price && (
                                  <span className="ml-2 text-slate-400 line-through">
                                    {Number(snap.original_price).toFixed(2)}
                                  </span>
                                )}
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-300 tabular-nums">
                                {Number(snap.min_price).toFixed(2)} –{' '}
                                {Number(snap.max_price).toFixed(2)} {snap.currency_code}
                              </TableCell>
                              <TableCell className="text-xs text-slate-300">
                                {snap.availability || '—'}
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-400">
                                {formatTimestamp(snap.observed_at)}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </CardContent>
                </Card>
              </TabsContent>

              <TabsContent value="reviews">
                <Card>
                  <CardHeader>
                    <div className="flex items-center justify-between">
                      <div>
                        <CardTitle className="text-base">Customer Review Summary</CardTitle>
                        <CardDescription>
                          {detail.review_summary_payload?.satisfaction_summary ||
                            'Review availability status'}
                        </CardDescription>
                      </div>
                      <Badge
                        variant={
                          detail.review_availability_status === 'available'
                            ? 'success'
                            : detail.review_availability_status === 'partial'
                              ? 'warning'
                              : 'muted'
                        }
                      >
                        {detail.review_availability_status}
                      </Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4 text-xs">
                    {detail.review_availability_status === 'unavailable' ||
                    !detail.review_summary_payload ? (
                      <div className="rounded-md border border-border bg-[#0d1524] p-4 text-slate-300">
                        {detail.review_summary_payload?.unavailable_reason ||
                          'No authorized review source or customer review observations were available.'}
                      </div>
                    ) : (
                      <div className="grid gap-4 md:grid-cols-2">
                        <div>
                          <p className="font-semibold text-emerald-300">Positive Themes</p>
                          <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-300">
                            {(detail.review_summary_payload.positive_themes ?? []).map((t, i) => (
                              <li key={i}>{t}</li>
                            ))}
                          </ul>
                        </div>
                        <div>
                          <p className="font-semibold text-amber-300">
                            Repeated Complaints & Feature Requests
                          </p>
                          <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-300">
                            {(detail.review_summary_payload.repeated_complaints ?? []).map(
                              (t, i) => (
                                <li key={`c-${i}`}>{t}</li>
                              ),
                            )}
                            {(detail.review_summary_payload.feature_requests ?? []).map((t, i) => (
                              <li key={`f-${i}`}>{t}</li>
                            ))}
                          </ul>
                        </div>
                      </div>
                    )}
                  </CardContent>
                </Card>
              </TabsContent>

              <TabsContent value="plan">
                <Card>
                  <CardContent className="space-y-4 p-5 text-xs">
                    {!detail.plan ? (
                      <p className="text-slate-400">Plan not recorded yet.</p>
                    ) : (
                      <>
                        <div>
                          <p className="font-semibold text-slate-200">Interpreted Objective</p>
                          <p className="mt-1 text-slate-300">{detail.plan.interpreted_objective}</p>
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <Badge variant="default">
                            Sources: {detail.plan.selected_sources.join(', ') || 'None'}
                          </Badge>
                          <Badge variant="muted">
                            Tasks Planned: {detail.plan.estimated_tasks_count}
                          </Badge>
                        </div>
                        {detail.plan.unsupported_requests.length > 0 && (
                          <div className="rounded-md border border-amber-500/30 bg-amber-950/20 p-3">
                            <p className="font-semibold text-amber-300">Unsupported Scope Notes</p>
                            <ul className="mt-1 list-disc space-y-1 pl-4 text-amber-100">
                              {detail.plan.unsupported_requests.map((item, idx) => (
                                <li key={idx}>{item}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </>
                    )}
                  </CardContent>
                </Card>
              </TabsContent>

              <TabsContent value="evidence">
                <Card>
                  <CardContent className="p-0">
                    {detail.evidence_references.length === 0 ? (
                      <div className="p-5">
                        <EmptyState
                          icon={CheckCircle2}
                          title="No evidence references stored yet"
                          description="Source URLs and raw evidence SHA-256 pointers appear here once collection finishes."
                        />
                      </div>
                    ) : (
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Entity</TableHead>
                            <TableHead>Source</TableHead>
                            <TableHead>Summary</TableHead>
                            <TableHead>Reference URL</TableHead>
                            <TableHead>Captured</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {detail.evidence_references.map((ev) => (
                            <TableRow key={ev.id}>
                              <TableCell>
                                <Badge variant="muted">{ev.entity_type}</Badge>
                              </TableCell>
                              <TableCell className="font-mono text-xs text-blue-300">
                                {ev.source_key || '—'}
                              </TableCell>
                              <TableCell className="text-xs text-slate-300">
                                {ev.evidence_summary || '—'}
                              </TableCell>
                              <TableCell className="max-w-xs truncate">
                                <a
                                  href={ev.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 font-mono text-xs text-blue-400 hover:text-blue-300"
                                >
                                  {ev.source_url}
                                  <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
                                </a>
                              </TableCell>
                              <TableCell className="font-mono text-xs text-slate-400">
                                {ev.captured_at ? formatTimestamp(ev.captured_at) : '—'}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </CardContent>
                </Card>
              </TabsContent>
            </Tabs>
          )}
        </div>
      )}
    </div>
  )
}
