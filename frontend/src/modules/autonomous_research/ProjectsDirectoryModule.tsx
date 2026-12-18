import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Archive, ArrowRight, Edit3, FolderKanban, Plus } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/hooks/useAuth'
import {
  useArchiveAutonomousProject,
  useAutonomousProjects,
  useUpdateAutonomousProject,
} from '@/hooks/useAutonomousResearch'
import type { AutonomousProject, AutonomousProjectStatus } from '@/types/autonomousResearch'

export function ProjectsDirectoryModule() {
  const { activeOrganizationId, activeOrganization } = useAuth()
  const isViewer = activeOrganization?.role === 'viewer'
  const [statusFilter, setStatusFilter] = useState<'all' | AutonomousProjectStatus>('all')
  const [editing, setEditing] = useState<AutonomousProject | null>(null)
  const [editName, setEditName] = useState('')
  const [editMarkets, setEditMarkets] = useState('')
  const [editCategories, setEditCategories] = useState('')
  const [archivingTarget, setArchivingTarget] = useState<AutonomousProject | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const projectsQuery = useAutonomousProjects({
    organizationId: activeOrganizationId,
    status: statusFilter === 'all' ? undefined : statusFilter,
  })
  const updateMut = useUpdateAutonomousProject()
  const archiveMut = useArchiveAutonomousProject()

  function openEdit(proj: AutonomousProject) {
    setActionError(null)
    setEditing(proj)
    setEditName(proj.name)
    setEditMarkets(proj.target_markets.join(', '))
    setEditCategories(proj.product_categories.join(', '))
  }

  async function submitEdit(e: React.FormEvent) {
    e.preventDefault()
    if (!editing) return
    setActionError(null)
    const markets = editMarkets
      .split(',')
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean)
    const categories = editCategories
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    if (!editName.trim() || markets.length === 0) {
      setActionError('Project name and at least one market code are required.')
      return
    }
    try {
      await updateMut.mutateAsync({
        projectId: editing.id,
        payload: {
          name: editName.trim(),
          target_markets: markets,
          product_categories: categories,
        },
      })
      setEditing(null)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to update project')
    }
  }

  async function confirmArchive() {
    if (!archivingTarget) return
    setActionError(null)
    try {
      await archiveMut.mutateAsync(archivingTarget.id)
      setArchivingTarget(null)
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to archive project')
    }
  }

  if (projectsQuery.isLoading) {
    return <LoadingState label="Loading autonomous research projects..." />
  }

  if (projectsQuery.isError) {
    return (
      <ErrorBanner
        title="Unable to load research projects"
        message={projectsQuery.error.message}
        onRetry={() => void projectsQuery.refetch()}
      />
    )
  }

  const projects = projectsQuery.data?.items ?? []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter projects">
          {(['all', 'active', 'archived'] as const).map((st) => (
            <Button
              key={st}
              type="button"
              size="sm"
              variant={statusFilter === st ? 'default' : 'outline'}
              onClick={() => setStatusFilter(st)}
            >
              {st === 'all' ? 'All Projects' : st === 'active' ? 'Active' : 'Archived'}
            </Button>
          ))}
        </div>
        {!isViewer && (
          <Button asChild size="sm">
            <Link to="/autonomous-research/new">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              New Research Project
            </Link>
          </Button>
        )}
      </div>

      {actionError && <ErrorBanner title="Action blocked" message={actionError} />}

      {projects.length === 0 ? (
        <EmptyState
          icon={FolderKanban}
          title="No research projects match the current filter"
          description="Create an autonomous research project to configure target markets, competitor scope, budgets, and conditional agents."
          action={
            !isViewer ? (
              <Button asChild>
                <Link to="/autonomous-research/new">Create Research Project</Link>
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {projects.map((proj) => (
            <Card key={proj.id} className="flex flex-col justify-between">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <CardTitle className="truncate text-base">{proj.name}</CardTitle>
                    <CardDescription className="font-mono text-[11px]">{proj.slug}</CardDescription>
                  </div>
                  <Badge variant={proj.status === 'active' ? 'success' : 'muted'}>
                    {proj.status}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {proj.description && <p className="text-xs text-slate-300">{proj.description}</p>}
                <div className="flex flex-wrap gap-1.5 text-[11px]">
                  {proj.target_markets.map((m) => (
                    <Badge key={m} variant="default">
                      {m}
                    </Badge>
                  ))}
                  {proj.product_categories.map((cat) => (
                    <Badge key={cat} variant="muted">
                      {cat}
                    </Badge>
                  ))}
                  {proj.require_plan_approval && (
                    <Badge variant="warning">Plan Gate Required</Badge>
                  )}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <div className="flex items-center gap-2">
                    {!isViewer && (
                      <>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => openEdit(proj)}
                        >
                          <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                          Edit
                        </Button>
                        {proj.status === 'active' && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => {
                              setActionError(null)
                              setArchivingTarget(proj)
                            }}
                          >
                            <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                            Archive
                          </Button>
                        )}
                      </>
                    )}
                  </div>
                  <Button asChild size="sm" variant="ghost">
                    <Link to={`/autonomous-research/projects/${proj.id}`}>
                      Project Details
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Edit Modal */}
      <Dialog open={Boolean(editing)} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent className="w-[calc(100vw-2rem)] sm:w-full">
          <DialogHeader>
            <DialogTitle>Edit Research Project</DialogTitle>
            <DialogDescription>
              Update market scope or product categories without mutating past executions.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={submitEdit} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="edit-proj-name">Project Name</Label>
              <Input
                id="edit-proj-name"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edit-proj-markets">Target Markets (comma-separated)</Label>
              <Input
                id="edit-proj-markets"
                value={editMarkets}
                onChange={(e) => setEditMarkets(e.target.value)}
                placeholder="US, GB, DE"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edit-proj-cats">Product Categories</Label>
              <Input
                id="edit-proj-cats"
                value={editCategories}
                onChange={(e) => setEditCategories(e.target.value)}
                placeholder="Audio, Consumer Electronics"
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={updateMut.isPending}>
                {updateMut.isPending ? 'Saving...' : 'Save Changes'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Archive Confirmation Modal */}
      <Dialog
        open={Boolean(archivingTarget)}
        onOpenChange={(open) => !open && setArchivingTarget(null)}
      >
        <DialogContent className="w-[calc(100vw-2rem)] sm:w-full">
          <DialogHeader>
            <DialogTitle>Archive Research Project?</DialogTitle>
            <DialogDescription>
              Archiving &ldquo;{archivingTarget?.name}&rdquo; preserves historical findings and
              reports cleanly while blocking new executions.
            </DialogDescription>
          </DialogHeader>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => setArchivingTarget(null)}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={confirmArchive}
              disabled={archiveMut.isPending}
            >
              {archiveMut.isPending ? 'Archiving...' : 'Confirm Archive'}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
