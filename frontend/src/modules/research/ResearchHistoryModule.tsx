import { History } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { ProjectStatusBadge } from '@/components/StatusBadge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useAuth } from '@/hooks/useAuth'
import { useProjects } from '@/hooks/useProjects'
import { formatTimestamp } from '@/lib/utils'

export function ResearchHistoryModule() {
  const { activeOrganization } = useAuth()
  const projectsQuery = useProjects(activeOrganization?.id)

  if (projectsQuery.isLoading) {
    return <LoadingState label="Loading research timeline..." />
  }

  if (projectsQuery.isError) {
    return (
      <ErrorBanner
        message={projectsQuery.error?.message || 'Unable to load research history'}
        onRetry={() => void projectsQuery.refetch()}
      />
    )
  }

  const projects = projectsQuery.data ?? []

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Project Configuration Log</CardTitle>
          <CardDescription>
            Persisted research project definitions created in {activeOrganization?.name ?? 'this workspace'}
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {projects.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={History}
                title="No project history recorded yet"
                description="Research projects created in the Research Workspace will appear here with creation and modification timestamps."
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Project</TableHead>
                  <TableHead>Market</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Created</TableHead>
                  <TableHead>Last Updated</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {projects.map((project) => (
                  <TableRow key={project.id}>
                    <TableCell className="font-medium text-slate-100">{project.name}</TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {project.market?.code ?? 'Unassigned'}
                    </TableCell>
                    <TableCell>
                      <ProjectStatusBadge status={project.status} />
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                      {formatTimestamp(project.created_at)}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                      {formatTimestamp(project.updated_at)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <EmptyState
        icon={History}
        badge="Phase 1 Foundation"
        title="Autonomous execution logs are not yet available"
        description="Automated agent runs, collection snapshots, and scheduled research audits have not been executed yet because autonomous data collection belongs to Phase 2+."
      />
    </div>
  )
}
