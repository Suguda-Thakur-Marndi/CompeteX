import { useState } from 'react'
import type { FormEvent } from 'react'
import {
  AlertTriangle,
  FlaskConical,
  Play,
  Plus,
  Search,
  Square,
  Trash2,
} from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { CollectionJobStatusBadge, ProjectStatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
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
import { useAuth } from '@/hooks/useAuth'
import {
  useCancelCollectionJob,
  useCollectionJobDetail,
  useCollectionJobs,
  useCreateCollectionJob,
  useSources,
} from '@/hooks/useCollections'
import { useMarkets } from '@/hooks/useMarkets'
import {
  useCreateProject,
  useDeleteProject,
  useProjects,
  useUpdateProject,
} from '@/hooks/useProjects'
import { formatTimestamp } from '@/lib/utils'
import { AutonomousResearchPanel } from '@/modules/research/AutonomousResearchPanel'
import type { CollectionMethod } from '@/types/collection'
import type { ProjectStatus } from '@/types/project'

export function ResearchWorkspaceModule() {
  const { activeOrganization } = useAuth()
  const projectsQuery = useProjects(activeOrganization?.id)
  const marketsQuery = useMarkets()
  const sourcesQuery = useSources()
  const jobsQuery = useCollectionJobs(activeOrganization?.id)

  const createProject = useCreateProject()
  const updateProject = useUpdateProject()
  const deleteProject = useDeleteProject()
  const createCollectionJob = useCreateCollectionJob()
  const cancelCollectionJob = useCancelCollectionJob()

  const [isDialogOpen, setIsDialogOpen] = useState(false)
  const [searchTerm, setSearchTerm] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | ProjectStatus>('all')

  const [name, setName] = useState('')
  const [targetCategory, setTargetCategory] = useState('')
  const [marketId, setMarketId] = useState<string>('none')
  const [description, setDescription] = useState('')
  const [formError, setFormError] = useState<string | null>(null)

  const [selectedJobProjectId, setSelectedJobProjectId] = useState<string>('none')
  const [selectedJobMarketId, setSelectedJobMarketId] = useState<string>('')
  const [selectedSourceKey, setSelectedSourceKey] = useState<string>('open_food_facts')
  const [collectionMethod, setCollectionMethod] = useState<CollectionMethod>('api')
  const [collectionQuery, setCollectionQuery] = useState('')
  const [targetUrl, setTargetUrl] = useState('')
  const [maxItems, setMaxItems] = useState('10')
  const [collectionError, setCollectionError] = useState<string | null>(null)
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)

  const jobDetailQuery = useCollectionJobDetail(selectedJobId)

  const canMutate = activeOrganization ? activeOrganization.role !== 'viewer' : false
  const projects = projectsQuery.data ?? []
  const markets = marketsQuery.data ?? []
  const sources = sourcesQuery.data ?? []
  const jobs = jobsQuery.data ?? []

  const effectiveMarketId = selectedJobMarketId || markets[0]?.id || ''
  const selectedSource = sources.find((src) => src.source_key === selectedSourceKey) ?? sources[0]
  const availableMethods = selectedSource?.supported_methods ?? ['api']
  const effectiveMethod = (
    availableMethods.includes(collectionMethod) ? collectionMethod : availableMethods[0]
  ) as CollectionMethod

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault()
    if (!activeOrganization) return
    setFormError(null)
    try {
      await createProject.mutateAsync({
        organization_id: activeOrganization.id,
        market_id: marketId === 'none' ? null : marketId,
        name,
        target_category: targetCategory || null,
        description: description || null,
        status: 'draft',
      })
      setName('')
      setTargetCategory('')
      setMarketId('none')
      setDescription('')
      setIsDialogOpen(false)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to create research project')
    }
  }

  const handleInitiateCollection = async (event: FormEvent) => {
    event.preventDefault()
    if (!activeOrganization) return
    setCollectionError(null)
    try {
      await createCollectionJob.mutateAsync({
        organization_id: activeOrganization.id,
        project_id: selectedJobProjectId === 'none' ? null : selectedJobProjectId,
        market_id: effectiveMarketId || null,
        source_key: selectedSource?.source_key || selectedSourceKey,
        query: collectionQuery.trim() || null,
        target_url: targetUrl.trim() || null,
        collection_method: effectiveMethod,
        max_items: Math.min(50, Math.max(1, Number(maxItems) || 10)),
      })
      setCollectionQuery('')
      setTargetUrl('')
    } catch (err) {
      setCollectionError(err instanceof Error ? err.message : 'Unable to initiate collection')
    }
  }

  if (projectsQuery.isLoading) {
    return <LoadingState label="Loading research workspace..." />
  }

  if (projectsQuery.isError) {
    return (
      <ErrorBanner
        message={projectsQuery.error?.message || 'Unable to load research projects'}
        onRetry={() => void projectsQuery.refetch()}
      />
    )
  }

  const filteredProjects = projects.filter((project) => {
    const matchesStatus = statusFilter === 'all' || project.status === statusFilter
    const query = searchTerm.trim().toLowerCase()
    const matchesQuery =
      !query ||
      project.name.toLowerCase().includes(query) ||
      (project.target_category ?? '').toLowerCase().includes(query)
    return matchesStatus && matchesQuery
  })

  return (
    <div className="space-y-8">
      <AutonomousResearchPanel />

      <Card>
        <CardHeader>
          <CardTitle>Initiate Data Collection</CardTitle>
          <CardDescription>
            Launch an asynchronous collection job against a configured source and target market
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleInitiateCollection} className="space-y-4">
            {collectionError && (
              <ErrorBanner title="Collection launch error" message={collectionError} />
            )}
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
              <div className="space-y-1.5">
                <Label htmlFor="collect-country">Country / Market</Label>
                <Select value={effectiveMarketId} onValueChange={setSelectedJobMarketId}>
                  <SelectTrigger id="collect-country">
                    <SelectValue placeholder="Select market" />
                  </SelectTrigger>
                  <SelectContent>
                    {markets.map((market) => (
                      <SelectItem key={market.id} value={market.id}>
                        {market.country_code} — {market.name} ({market.currency_code})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="collect-source">Data Source</Label>
                <Select value={selectedSource?.source_key ?? selectedSourceKey} onValueChange={setSelectedSourceKey}>
                  <SelectTrigger id="collect-source">
                    <SelectValue placeholder="Select source" />
                  </SelectTrigger>
                  <SelectContent>
                    {sources.map((src) => (
                      <SelectItem key={src.id} value={src.source_key}>
                        {src.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="collect-method">Collection Method</Label>
                <Select
                  value={effectiveMethod}
                  onValueChange={(value) => setCollectionMethod(value as CollectionMethod)}
                >
                  <SelectTrigger id="collect-method">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {availableMethods.map((method) => (
                      <SelectItem key={method} value={method}>
                        {method.toUpperCase()}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="collect-project">Research Project (Optional)</Label>
                <Select value={selectedJobProjectId} onValueChange={setSelectedJobProjectId}>
                  <SelectTrigger id="collect-project">
                    <SelectValue placeholder="Optional project" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">Unassigned</SelectItem>
                    {projects.map((project) => (
                      <SelectItem key={project.id} value={project.id}>
                        {project.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-3">
              {effectiveMethod === 'api' ? (
                <div className="space-y-1.5 md:col-span-2">
                  <Label htmlFor="collect-query">Search Query or Barcode (GTIN / EAN)</Label>
                  <Input
                    id="collect-query"
                    value={collectionQuery}
                    onChange={(e) => setCollectionQuery(e.target.value)}
                    placeholder="e.g., coffee, chocolate, 3017620422003 (or leave blank for latest market prices)"
                  />
                </div>
              ) : (
                <div className="space-y-1.5 md:col-span-2">
                  <Label htmlFor="collect-url">Permitted Target Product URL</Label>
                  <Input
                    id="collect-url"
                    type="url"
                    required
                    value={targetUrl}
                    onChange={(e) => setTargetUrl(e.target.value)}
                    placeholder="https://example.com/permitted-product-page"
                  />
                </div>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="collect-max">Max Items</Label>
                <div className="flex gap-2">
                  <Input
                    id="collect-max"
                    type="number"
                    min={1}
                    max={50}
                    value={maxItems}
                    onChange={(e) => setMaxItems(e.target.value)}
                  />
                  <Button
                    type="submit"
                    disabled={!canMutate || createCollectionJob.isPending || sources.length === 0}
                  >
                    <Play className="h-4 w-4" aria-hidden="true" />
                    {createCollectionJob.isPending ? 'Queuing...' : 'Collect'}
                  </Button>
                </div>
              </div>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Collection Jobs & Execution Telemetry</CardTitle>
          <CardDescription>
            Live PostgreSQL & Redis job statuses, extracted counts, and failure logs
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {jobs.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={Play}
                title="No collection jobs run yet"
                description="Initiate a collection job above to discover products, store raw evidence references, and record price observations."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Source</TableHead>
                  <TableHead>Market</TableHead>
                  <TableHead>Query / Target</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Extracted / Prices</TableHead>
                  <TableHead>Created</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {jobs.map((job) => {
                  const isActive =
                    job.status === 'pending' || job.status === 'queued' || job.status === 'running'
                  return (
                    <TableRow key={job.id}>
                      <TableCell className="font-mono text-xs text-blue-300">
                        {job.source_key ?? job.source_id}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-300">
                        {job.market_code ?? '—'}
                      </TableCell>
                      <TableCell className="max-w-xs truncate text-xs text-slate-300">
                        {job.query || job.target_url || 'Latest currency feed'}
                      </TableCell>
                      <TableCell>
                        <CollectionJobStatusBadge status={job.status} />
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-300 tabular-nums">
                        {job.items_extracted} / {job.prices_recorded}
                        {job.errors_count > 0 && (
                          <span className="ml-2 text-amber-400">({job.errors_count} err)</span>
                        )}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                        {formatTimestamp(job.created_at)}
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="inline-flex items-center gap-2">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => setSelectedJobId(job.id)}
                          >
                            Inspect
                          </Button>
                          {isActive && canMutate && (
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              onClick={() => cancelCollectionJob.mutate(job.id)}
                            >
                              <Square className="h-3.5 w-3.5" aria-hidden="true" />
                              Cancel
                            </Button>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog open={Boolean(selectedJobId)} onOpenChange={(open) => !open && setSelectedJobId(null)}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Collection Job Diagnostics</DialogTitle>
            <DialogDescription>
              Job execution summary and recorded collection errors
            </DialogDescription>
          </DialogHeader>
          {jobDetailQuery.isLoading ? (
            <LoadingState label="Loading job details..." />
          ) : jobDetailQuery.data ? (
            <div className="space-y-4 text-xs">
              <div className="grid grid-cols-2 gap-3 rounded-md border border-border bg-[#0d1524] p-3">
                <div>
                  <span className="text-slate-400">Status: </span>
                  <CollectionJobStatusBadge status={jobDetailQuery.data.status} />
                </div>
                <div className="font-mono text-slate-300">
                  Attempts: {jobDetailQuery.data.attempts}/{jobDetailQuery.data.max_attempts}
                </div>
                <div className="font-mono text-slate-300">
                  Discovered: {jobDetailQuery.data.items_discovered}
                </div>
                <div className="font-mono text-slate-300">
                  Prices Recorded: {jobDetailQuery.data.prices_recorded}
                </div>
              </div>
              {jobDetailQuery.data.error_summary && (
                <ErrorBanner
                  title="Summary"
                  message={jobDetailQuery.data.error_summary}
                />
              )}
              {jobDetailQuery.data.errors.length === 0 ? (
                <p className="text-slate-400">No stage errors recorded for this job.</p>
              ) : (
                <div className="max-h-60 space-y-2 overflow-y-auto">
                  {jobDetailQuery.data.errors.map((err) => (
                    <div
                      key={err.id}
                      className="rounded-md border border-amber-500/30 bg-amber-950/20 p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-1.5 font-mono font-semibold text-amber-300">
                          <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                          {err.stage} · {err.error_code}
                        </span>
                        <span className="font-mono text-[11px] text-slate-400">
                          {formatTimestamp(err.occurred_at)}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-200">{err.message}</p>
                      {err.target_url && (
                        <p className="mt-1 truncate font-mono text-[11px] text-slate-400">
                          {err.target_url}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : null}
        </DialogContent>
      </Dialog>

      <div className="space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-1 flex-col gap-3 sm:flex-row sm:items-center">
            <div className="relative w-full max-w-xs">
              <Search
                className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500"
                aria-hidden="true"
              />
              <Input
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Filter projects or categories..."
                aria-label="Filter research projects"
                className="pl-9"
              />
            </div>
            <Select
              value={statusFilter}
              onValueChange={(value) => setStatusFilter(value as 'all' | ProjectStatus)}
            >
              <SelectTrigger className="w-full sm:w-44" aria-label="Filter by project status">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Statuses</SelectItem>
                <SelectItem value="draft">Draft</SelectItem>
                <SelectItem value="configured">Configured</SelectItem>
                <SelectItem value="archived">Archived</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <Dialog open={isDialogOpen} onOpenChange={setIsDialogOpen}>
            <DialogTrigger asChild>
              <Button type="button" disabled={!canMutate}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                New Research Project
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Create Research Project</DialogTitle>
                <DialogDescription>
                  Define scope and target market for an upcoming intelligence initiative.
                </DialogDescription>
              </DialogHeader>
              <form onSubmit={handleCreate} className="space-y-4">
                {formError && <ErrorBanner title="Validation error" message={formError} />}
                <div className="space-y-1.5">
                  <Label htmlFor="project-name">Project Name</Label>
                  <Input
                    id="project-name"
                    required
                    minLength={2}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g., EU Specialty Coffee Equipment"
                  />
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="project-category">Target Category</Label>
                    <Input
                      id="project-category"
                      value={targetCategory}
                      onChange={(e) => setTargetCategory(e.target.value)}
                      placeholder="e.g., Kitchen Appliances"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="project-market">Target Market</Label>
                    <Select value={marketId} onValueChange={setMarketId}>
                      <SelectTrigger id="project-market">
                        <SelectValue placeholder="Optional market" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="none">Unassigned</SelectItem>
                        {markets.map((market) => (
                          <SelectItem key={market.id} value={market.id}>
                            {market.code} — {market.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="project-description">Research Brief / Notes</Label>
                  <Textarea
                    id="project-description"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Outline target categories, assortment goals, or monitoring scope..."
                  />
                </div>
                <div className="flex justify-end gap-2 pt-2">
                  <Button type="button" variant="outline" onClick={() => setIsDialogOpen(false)}>
                    Cancel
                  </Button>
                  <Button type="submit" disabled={createProject.isPending}>
                    {createProject.isPending ? 'Creating...' : 'Create Project'}
                  </Button>
                </div>
              </form>
            </DialogContent>
          </Dialog>
        </div>

        {filteredProjects.length === 0 ? (
          <EmptyState
            icon={FlaskConical}
            title={
              projects.length === 0
                ? 'No research projects configured yet'
                : 'No matching research projects'
            }
            description={
              projects.length === 0
                ? 'Create a research project to organize target markets and category scope alongside your collection runs.'
                : 'Adjust your search query or status filter to inspect existing projects.'
            }
            action={
              projects.length === 0 && canMutate ? (
                <Button type="button" onClick={() => setIsDialogOpen(true)}>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  Create First Project
                </Button>
              ) : undefined
            }
          />
        ) : (
          <Card>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Project</TableHead>
                    <TableHead>Category</TableHead>
                    <TableHead>Market</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Updated</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredProjects.map((project) => (
                    <TableRow key={project.id}>
                      <TableCell>
                        <div className="space-y-0.5">
                          <p className="font-medium text-slate-100">{project.name}</p>
                          {project.description && (
                            <p className="line-clamp-1 max-w-md text-xs text-slate-400">
                              {project.description}
                            </p>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="text-slate-300">
                        {project.target_category || '—'}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-300">
                        {project.market
                          ? `${project.market.code} (${project.market.currency_code})`
                          : '—'}
                      </TableCell>
                      <TableCell>
                        <ProjectStatusBadge status={project.status} />
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                        {formatTimestamp(project.updated_at)}
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="inline-flex items-center gap-2">
                          {canMutate && (
                            <Select
                              value={project.status}
                              onValueChange={(nextStatus) =>
                                updateProject.mutate({
                                  projectId: project.id,
                                  payload: { status: nextStatus as ProjectStatus },
                                })
                              }
                            >
                              <SelectTrigger
                                className="h-8 w-32 text-xs"
                                aria-label={`Change status for ${project.name}`}
                              >
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="draft">Draft</SelectItem>
                                <SelectItem value="configured">Configured</SelectItem>
                                <SelectItem value="archived">Archived</SelectItem>
                              </SelectContent>
                            </Select>
                          )}
                          {canMutate && (
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              aria-label={`Delete ${project.name}`}
                              onClick={() => deleteProject.mutate(project.id)}
                            >
                              <Trash2
                                className="h-4 w-4 text-slate-400 hover:text-red-400"
                                aria-hidden="true"
                              />
                            </Button>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}
