import { History } from 'lucide-react'
import { Link } from 'react-router-dom'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { ProjectStatusBadge, ResearchExecutionStatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useAgentExecutions } from '@/hooks/useAgentResearch'
import { useAuth } from '@/hooks/useAuth'
import { useProjects } from '@/hooks/useProjects'
import { formatTimestamp } from '@/lib/utils'

export function ResearchHistoryModule() {
  const { activeOrganization } = useAuth()
  const projectsQuery = useProjects(activeOrganization?.id)
  const executionsQuery = useAgentExecutions(activeOrganization?.id)

  if (projectsQuery.isLoading || executionsQuery.isLoading) {
    return <LoadingState label="Loading research timeline..." />
  }

  if (projectsQuery.isError || executionsQuery.isError) {
    return (
      <ErrorBanner
        message={
          projectsQuery.error?.message ||
          executionsQuery.error?.message ||
          'Unable to load research history'
        }
        onRetry={() => {
          void projectsQuery.refetch()
          void executionsQuery.refetch()
        }}
      />
    )
  }

  const projects = projectsQuery.data ?? []
  const executions = executionsQuery.data ?? []

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Autonomous Research Executions</CardTitle>
          <CardDescription>
            Past multi-agent research runs, completion status, covered countries, and verified
            observation counts
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {executions.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={History}
                badge="Phase 3 Autonomous Engine"
                title="Autonomous execution logs are not yet available"
                description="Start an autonomous research run in the Research Workspace to record execution timelines, verified observations, and market insights."
                action={
                  <Button asChild size="sm">
                    <Link to="/research">Open Research Workspace</Link>
                  </Button>
                }
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Research Objective</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Countries</TableHead>
                  <TableHead>Verified Obs.</TableHead>
                  <TableHead>Date</TableHead>
                  <TableHead className="text-right">Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {executions.map((exec) => (
                  <TableRow key={exec.id}>
                    <TableCell>
                      <div className="space-y-0.5">
                        <p className="max-w-md truncate font-medium text-slate-100">
                          {exec.objective}
                        </p>
                        <p className="font-mono text-[11px] text-slate-400">
                          {exec.research_depth} · {exec.total_tokens.toLocaleString()} tokens
                        </p>
                      </div>
                    </TableCell>
                    <TableCell>
                      <ResearchExecutionStatusBadge status={exec.status} />
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {exec.target_countries.join(', ')}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-emerald-300 tabular-nums">
                      {exec.verified_observations_count}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                      {formatTimestamp(exec.created_at)}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button asChild variant="outline" size="sm">
                        <Link to={`/research?execution=${exec.id}`}>Inspect</Link>
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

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
    </div>
  )
}
