import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { AlertTriangle, Bot, CheckCircle2, Play, Sparkles } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAuth } from '@/hooks/useAuth'
import {
  useAutonomousDashboard,
  useAutonomousProjectDetail,
  useCreateAutonomousProject,
  useGenerateExecutionPlan,
  useStartAutonomousExecution,
  useUpsertObjective,
} from '@/hooks/useAutonomousResearch'
import { PlanApprovalBadge } from '@/modules/autonomous_research/AutonomousBadges'
import type {
  AutonomousProjectDetail,
  ResearchDepth,
  ResearchExecutionPlan,
  ServerBudgetBounds,
  AgentDescriptor,
} from '@/types/autonomousResearch'

interface ObjectivePreset {
  id: string
  label: string
  title: string
  text: string
  agents: string[]
}

const OBJECTIVE_PRESETS: ObjectivePreset[] = [
  {
    id: 'competitor_discovery',
    label: 'Competitor Discovery',
    title: 'Discover authorized peer brands and stores',
    text: 'Discover competing brands and online stores using authorized connectors cleanly.',
    agents: ['competitor_discovery', 'market_intelligence'],
  },
  {
    id: 'product_comparison',
    label: 'Product Comparison',
    title: 'Compare SKU attributes and tri-state feature gaps',
    text: 'Compare product specifications, SKUs, entity resolution matches, and warranty gaps.',
    agents: ['product_intelligence'],
  },
  {
    id: 'regional_price',
    label: 'Regional Price Intelligence',
    title: 'Evaluate multi-currency prices and FX trends',
    text: 'Analyze regional pricing, historical prices, FX conversions, and eligible price forecasts.',
    agents: ['pricing_intelligence'],
  },
  {
    id: 'discount_analysis',
    label: 'Discount Analysis',
    title: 'Assess promotional discounts and what-if campaigns',
    text: 'Analyze discount anomalies, competitor price drops, and evaluate discount simulations.',
    agents: ['pricing_intelligence', 'strategic_decision'],
  },
  {
    id: 'customer_reviews',
    label: 'Customer Review Intelligence',
    title: 'Extract recurring complaints & satisfaction signals',
    text: 'Analyze authorized customer review sentiment, recurring complaints, and unmet needs.',
    agents: ['customer_intelligence'],
  },
  {
    id: 'market_positioning',
    label: 'Market Positioning',
    title: 'Benchmark competitor assortment & market gaps',
    text: 'Benchmark assortment breadth, market positioning, and verified opportunity gaps.',
    agents: ['market_intelligence', 'product_intelligence'],
  },
  {
    id: 'strategic_opportunity',
    label: 'Strategic Opportunity Discovery',
    title: 'Simulate and rank evidence-backed strategic actions',
    text: 'Identify market gaps, run deterministic Phase 7 what-if simulations, and recommend actions.',
    agents: ['pricing_intelligence', 'market_intelligence', 'strategic_decision'],
  },
  {
    id: 'comprehensive',
    label: 'Comprehensive Competitor Research',
    title: 'Full multi-agent competitive intelligence synthesis',
    text: 'Conduct full discovery, product comparison, pricing, customer feedback, market positioning, and strategy recommendations.',
    agents: [
      'competitor_discovery',
      'product_intelligence',
      'pricing_intelligence',
      'customer_intelligence',
      'market_intelligence',
      'strategic_decision',
    ],
  },
]

export function ObjectiveBuilderModule() {
  const { activeOrganizationId, activeOrganization } = useAuth()
  const isViewer = activeOrganization?.role === 'viewer'
  const [searchParams] = useSearchParams()
  const existingProjectId = searchParams.get('projectId') || undefined

  const dashboardQuery = useAutonomousDashboard(activeOrganizationId)
  const existingProjQuery = useAutonomousProjectDetail(existingProjectId)

  if (!activeOrganizationId) {
    return (
      <EmptyState
        icon={Bot}
        title="Organization required"
        description="Select an organization workspace in the sidebar before configuring a research objective."
      />
    )
  }

  if (isViewer) {
    return (
      <EmptyState
        icon={AlertTriangle}
        title="Viewer role is read-only"
        description="Your current organization role (viewer) can inspect dashboards, findings, reports, and approvals, but cannot create or launch autonomous research executions."
      />
    )
  }

  if (dashboardQuery.isLoading || (existingProjectId && existingProjQuery.isLoading)) {
    return <LoadingState label="Loading agent catalog & server budget bounds..." />
  }

  if (dashboardQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load builder configuration"
        message={dashboardQuery.error.message}
        onRetry={() => void dashboardQuery.refetch()}
      />
    )
  }

  return (
    <ObjectiveBuilderForm
      key={existingProjQuery.data?.id ?? existingProjectId ?? 'new'}
      activeOrganizationId={activeOrganizationId}
      existingProjectId={existingProjectId}
      initialProject={existingProjQuery.data}
      bounds={dashboardQuery.data!.server_budget_limits}
      agentCatalog={dashboardQuery.data!.agent_catalog}
    />
  )
}

function ObjectiveBuilderForm({
  activeOrganizationId,
  existingProjectId,
  initialProject,
  bounds,
  agentCatalog,
}: {
  activeOrganizationId: string
  existingProjectId?: string
  initialProject?: AutonomousProjectDetail
  bounds: ServerBudgetBounds
  agentCatalog: AgentDescriptor[]
}) {
  const navigate = useNavigate()
  const createProjMut = useCreateAutonomousProject()
  const upsertObjMut = useUpsertObjective()
  const genPlanMut = useGenerateExecutionPlan()
  const launchMut = useStartAutonomousExecution()

  const [projectName, setProjectName] = useState(initialProject?.name ?? '')
  const [description, setDescription] = useState(initialProject?.description ?? '')
  const [objectiveTitle, setObjectiveTitle] = useState(
    initialProject?.active_objective?.title ?? '',
  )
  const [objectiveText, setObjectiveText] = useState(
    initialProject?.active_objective?.objective_text ?? '',
  )
  const [marketsText, setMarketsText] = useState(
    initialProject?.target_markets.join(', ') ?? 'US',
  )
  const [competitorsText, setCompetitorsText] = useState(
    initialProject?.competitor_scope.join(', ') ?? '',
  )
  const [categoriesText, setCategoriesText] = useState(
    initialProject?.product_categories.join(', ') ?? '',
  )
  const [depth, setDepth] = useState<ResearchDepth>(
    initialProject?.active_objective?.research_depth ?? 'standard',
  )
  const [selectedAgents, setSelectedAgents] = useState<string[]>([])
  const [maxToolCalls, setMaxToolCalls] = useState('30')
  const [maxTokens, setMaxTokens] = useState('120000')
  const [maxCostUsd, setMaxCostUsd] = useState('2.50')
  const [requirePlanApproval, setRequirePlanApproval] = useState(
    initialProject?.require_plan_approval ?? false,
  )
  const [requireActionApproval, setRequireActionApproval] = useState(
    initialProject?.require_action_approval ?? true,
  )
  const [requireSod, setRequireSod] = useState(false)
  const [allowLiveCollection, setAllowLiveCollection] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [previewPlan, setPreviewPlan] = useState<{
    projectId: string
    objectiveId: string
    plan: ResearchExecutionPlan
  } | null>(null)

  const selectableAgents = agentCatalog.filter((a) => !a.is_mandatory)

  function applyPreset(preset: ObjectivePreset) {
    setObjectiveTitle(preset.title)
    setObjectiveText(preset.text)
    setSelectedAgents(preset.agents)
    if (!projectName && !existingProjectId) {
      setProjectName(preset.label)
    }
  }

  function toggleAgent(agentKey: string) {
    setSelectedAgents((prev) =>
      prev.includes(agentKey) ? prev.filter((k) => k !== agentKey) : [...prev, agentKey],
    )
  }

  function parseLists() {
    const markets = marketsText
      .split(',')
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean)
    const competitors = competitorsText
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    const categories = categoriesText
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    return { markets, competitors, categories }
  }

  function validateInputs(): boolean {
    const { markets } = parseLists()
    if (!existingProjectId && projectName.trim().length < 2) {
      setFormError('Project name must be at least 2 characters.')
      return false
    }
    if (objectiveTitle.trim().length < 3 || objectiveText.trim().length < 8) {
      setFormError('Objective title (>= 3 chars) and description (>= 8 chars) are required.')
      return false
    }
    if (markets.length === 0) {
      setFormError('Provide at least one target country code (e.g., US, GB, DE).')
      return false
    }
    const toolsNum = Number(maxToolCalls)
    if (Number.isNaN(toolsNum) || toolsNum < 1 || toolsNum > bounds.hard_max_tool_calls) {
      setFormError(
        `Max tool calls must be between 1 and server hard cap ${bounds.hard_max_tool_calls}.`,
      )
      return false
    }
    const tokensNum = Number(maxTokens)
    if (Number.isNaN(tokensNum) || tokensNum < 100 || tokensNum > bounds.hard_max_tokens) {
      setFormError(`Max tokens must be between 100 and server hard cap ${bounds.hard_max_tokens}.`)
      return false
    }
    return true
  }

  async function ensureProjectAndObjective(): Promise<{ projectId: string; objectiveId: string }> {
    const { markets, competitors, categories } = parseLists()
    const budgetLimits = {
      max_tool_calls: Number(maxToolCalls),
      max_tokens: Number(maxTokens),
      max_cost_usd: maxCostUsd.trim() ? maxCostUsd.trim() : null,
    }
    if (existingProjectId) {
      const obj = await upsertObjMut.mutateAsync({
        projectId: existingProjectId,
        payload: {
          title: objectiveTitle.trim(),
          objective_text: objectiveText.trim(),
          target_countries: markets,
          competitor_hints: competitors,
          product_categories: categories,
          research_depth: depth,
          requested_agents: selectedAgents,
          budget_limits: budgetLimits,
        },
      })
      return { projectId: existingProjectId, objectiveId: obj.id }
    }
    const created = await createProjMut.mutateAsync({
      organization_id: activeOrganizationId!,
      name: projectName.trim(),
      description: description.trim() || undefined,
      target_markets: markets,
      competitor_scope: competitors,
      product_categories: categories,
      require_plan_approval: requirePlanApproval,
      require_action_approval: requireActionApproval,
      require_separation_of_duties: requireSod,
      objective_title: objectiveTitle.trim(),
      objective_text: objectiveText.trim(),
      research_depth: depth,
      requested_agents: selectedAgents,
      budget_limits: budgetLimits,
    })
    return {
      projectId: created.id,
      objectiveId: created.active_objective!.id,
    }
  }

  async function handlePreviewPlan(e: React.FormEvent) {
    e.preventDefault()
    setFormError(null)
    if (!validateInputs()) return
    try {
      const target = await ensureProjectAndObjective()
      const plan = await genPlanMut.mutateAsync({
        projectId: target.projectId,
        payload: {
          objective_id: target.objectiveId,
          requested_agents: selectedAgents,
          budget_limits: {
            max_tool_calls: Number(maxToolCalls),
            max_tokens: Number(maxTokens),
            max_cost_usd: maxCostUsd.trim() || null,
          },
          require_plan_approval: requirePlanApproval,
        },
      })
      setPreviewPlan({ ...target, plan })
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Failed to build execution plan')
    }
  }

  async function handleLaunch(e?: React.FormEvent) {
    e?.preventDefault()
    setFormError(null)
    if (!validateInputs()) return
    try {
      const target = previewPlan ?? (await ensureProjectAndObjective())
      const exec = await launchMut.mutateAsync({
        projectId: target.projectId,
        payload: {
          objective_id: target.objectiveId,
          execution_plan_id: previewPlan?.plan.id,
          research_depth: depth,
          requested_agents: selectedAgents,
          budget_limits: {
            max_tool_calls: Number(maxToolCalls),
            max_tokens: Number(maxTokens),
            max_cost_usd: maxCostUsd.trim() || null,
          },
          require_plan_approval: requirePlanApproval,
          require_action_approval: requireActionApproval,
          allow_live_collection: allowLiveCollection,
        },
      })
      navigate(`/autonomous-research/${exec.id}/execution`)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Failed to start autonomous research')
    }
  }

  const isBusy =
    createProjMut.isPending || upsertObjMut.isPending || genPlanMut.isPending || launchMut.isPending

  return (
    <div className="space-y-6">
      {/* Objective Presets */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Objective Templates</CardTitle>
          <CardDescription>
            Choose an objective archetype or write custom competitive intelligence constraints below.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {OBJECTIVE_PRESETS.map((preset) => (
            <Button
              key={preset.id}
              type="button"
              variant="outline"
              size="sm"
              onClick={() => applyPreset(preset)}
            >
              {preset.label}
            </Button>
          ))}
        </CardContent>
      </Card>

      {formError && <ErrorBanner title="Validation or launch error" message={formError} />}

      <form onSubmit={handleLaunch} className="space-y-6">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                {existingProjectId ? 'Revise Project Objective' : '1. Project & Scope'}
              </CardTitle>
              <CardDescription>
                Define research markets, depth, competitor hints, and product categories.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {!existingProjectId && (
                <>
                  <div className="space-y-1.5">
                    <Label htmlFor="proj-name">Project Name</Label>
                    <Input
                      id="proj-name"
                      value={projectName}
                      onChange={(e) => setProjectName(e.target.value)}
                      placeholder="e.g. Q1 US Consumer Audio Competitive Brief"
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="proj-desc">Description (optional)</Label>
                    <Input
                      id="proj-desc"
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      placeholder="Executive context for this research campaign"
                    />
                  </div>
                </>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="obj-title">Objective Title</Label>
                <Input
                  id="obj-title"
                  value={objectiveTitle}
                  onChange={(e) => setObjectiveTitle(e.target.value)}
                  placeholder="Short research objective summary"
                  required
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="obj-text">Objective Prompt & Constraints</Label>
                <textarea
                  id="obj-text"
                  rows={4}
                  value={objectiveText}
                  onChange={(e) => setObjectiveText(e.target.value)}
                  placeholder="Specify target competitors, pricing questions, products to match, or customer review analysis requirements..."
                  className="flex w-full rounded-md border border-input bg-[#0b1220] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  required
                />
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="target-markets">Target Countries</Label>
                  <Input
                    id="target-markets"
                    value={marketsText}
                    onChange={(e) => setMarketsText(e.target.value)}
                    placeholder="US, GB, DE"
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="research-depth">Research Depth</Label>
                  <Select value={depth} onValueChange={(v) => setDepth(v as ResearchDepth)}>
                    <SelectTrigger id="research-depth" aria-label="Research Depth">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="quick">Quick (9 agents max / 20 tools)</SelectItem>
                      <SelectItem value="standard">Standard (12 agents / 36 tools)</SelectItem>
                      <SelectItem value="deep">Deep (16 agents / 54 tools)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="comp-hints">Competitor Hints (optional)</Label>
                  <Input
                    id="comp-hints"
                    value={competitorsText}
                    onChange={(e) => setCompetitorsText(e.target.value)}
                    placeholder="PeerBrand A, PeerBrand B"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="prod-cats">Product Categories (optional)</Label>
                  <Input
                    id="prod-cats"
                    value={categoriesText}
                    onChange={(e) => setCategoriesText(e.target.value)}
                    placeholder="Audio, Coffee"
                  />
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">2. Agents, Budgets & Governance Policy</CardTitle>
              <CardDescription>
                Client agent selections are hints; backend planner & tool allowlists enforce strict
                policy and hard caps (max {bounds.hard_max_tool_calls} tool calls,{' '}
                {bounds.hard_max_tokens.toLocaleString()} tokens).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="space-y-2">
                <p className="text-xs font-medium text-slate-300">
                  Requested Domain & Decision Agents (leave blank for automatic planner routing)
                </p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {selectableAgents.map((ag) => {
                    const checked = selectedAgents.includes(ag.agent_key)
                    return (
                      <label
                        key={ag.agent_key}
                        className="flex cursor-pointer items-start gap-2.5 rounded-md border border-border bg-[#0b1220] p-2.5 text-xs hover:border-blue-500/40"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleAgent(ag.agent_key)}
                          className="mt-0.5 rounded border-slate-600"
                        />
                        <div className="min-w-0">
                          <p className="font-medium text-slate-100">{ag.display_name}</p>
                          <p className="font-mono text-[10px] text-slate-400">{ag.phase_role}</p>
                        </div>
                      </label>
                    )
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="space-y-1.5">
                  <Label htmlFor="max-tool-calls">
                    Max Tool Calls (&le; {bounds.hard_max_tool_calls})
                  </Label>
                  <Input
                    id="max-tool-calls"
                    type="number"
                    min={1}
                    max={bounds.hard_max_tool_calls}
                    value={maxToolCalls}
                    onChange={(e) => setMaxToolCalls(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="max-tokens">
                    Max Tokens (&le; {bounds.hard_max_tokens.toLocaleString()})
                  </Label>
                  <Input
                    id="max-tokens"
                    type="number"
                    min={100}
                    max={bounds.hard_max_tokens}
                    value={maxTokens}
                    onChange={(e) => setMaxTokens(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="max-cost">Max Cost USD (optional)</Label>
                  <Input
                    id="max-cost"
                    value={maxCostUsd}
                    onChange={(e) => setMaxCostUsd(e.target.value)}
                    placeholder="2.50"
                  />
                </div>
              </div>

              <div className="space-y-2 rounded-md border border-border bg-[#0b1220] p-3 text-xs">
                <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                  Human-in-the-Loop Governance Gates
                </p>
                <label className="flex items-center gap-2 text-slate-200">
                  <input
                    type="checkbox"
                    checked={requirePlanApproval}
                    onChange={(e) => setRequirePlanApproval(e.target.checked)}
                  />
                  Pause for explicit plan approval before executing domain agents
                </label>
                <label className="flex items-center gap-2 text-slate-200">
                  <input
                    type="checkbox"
                    checked={requireActionApproval}
                    onChange={(e) => setRequireActionApproval(e.target.checked)}
                  />
                  Pause for approval before consequential strategic actions
                </label>
                <label className="flex items-center gap-2 text-slate-200">
                  <input
                    type="checkbox"
                    checked={requireSod}
                    onChange={(e) => setRequireSod(e.target.checked)}
                  />
                  Enforce Separation of Duties (requester cannot self-approve)
                </label>
                <label className="flex items-center gap-2 text-slate-200">
                  <input
                    type="checkbox"
                    checked={allowLiveCollection}
                    onChange={(e) => setAllowLiveCollection(e.target.checked)}
                  />
                  Allow governed live Phase 8 connector collection within granted policies
                </label>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2">
                <Button type="button" variant="outline" disabled={isBusy} onClick={handlePreviewPlan}>
                  <Sparkles className="h-4 w-4" aria-hidden="true" />
                  {genPlanMut.isPending ? 'Generating Plan...' : 'Preview Execution Plan'}
                </Button>
                <Button type="submit" disabled={isBusy}>
                  <Play className="h-4 w-4" aria-hidden="true" />
                  {launchMut.isPending ? 'Launching...' : 'Launch Autonomous Research'}
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      </form>

      {/* Persisted Agent 1 Plan Preview Card */}
      {previewPlan && (
        <Card className="border-blue-500/40 bg-[#0d1628]">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle className="flex items-center gap-2 text-base">
                  <CheckCircle2 className="h-4 w-4 text-blue-400" aria-hidden="true" />
                  Generated Research Execution Plan (v{previewPlan.plan.version})
                </CardTitle>
                <CardDescription className="font-mono text-xs">
                  Hash: {previewPlan.plan.plan_hash.slice(0, 16)}...
                </CardDescription>
              </div>
              <PlanApprovalBadge status={previewPlan.plan.approval_status} />
            </div>
          </CardHeader>
          <CardContent className="space-y-3 text-xs text-slate-300">
            <p>
              <strong>Interpreted Objective:</strong> {previewPlan.plan.interpreted_objective}
            </p>
            <div className="flex flex-wrap gap-1.5">
              <span className="text-slate-400">Selected Agents:</span>
              {previewPlan.plan.selected_agents.map((ag) => (
                <Badge key={ag} variant="default">
                  {ag}
                </Badge>
              ))}
            </div>
            <div className="flex flex-wrap gap-1.5">
              <span className="text-slate-400">Sources:</span>
              {previewPlan.plan.selected_sources.map((src) => (
                <Badge key={src} variant="muted">
                  {src}
                </Badge>
              ))}
            </div>
            {previewPlan.plan.missing_information.length > 0 && (
              <div className="rounded border border-amber-500/30 bg-amber-950/20 p-2.5 text-amber-200">
                Missing / Disclosure: {previewPlan.plan.missing_information.join(' | ')}
              </div>
            )}
            <div className="flex flex-wrap justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => navigate(`/autonomous-research/projects/${previewPlan.projectId}`)}
              >
                Open Project Details
              </Button>
              <Button type="button" size="sm" onClick={() => handleLaunch()}>
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                Launch Using This Plan
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
