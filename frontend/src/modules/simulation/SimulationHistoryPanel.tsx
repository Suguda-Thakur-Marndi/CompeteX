import { History, Play, Trash2 } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { Badge } from '@/components/ui/badge'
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
import { formatTimestamp } from '@/lib/utils'
import type { SimulationRun, SimulationScenario } from '@/types/simulation'

interface SimulationHistoryPanelProps {
  scenarios: SimulationScenario[]
  runs: SimulationRun[]
  isMutating: boolean
  onInspectRun: (runId: string) => void
  onRerunScenario: (scenario: SimulationScenario) => Promise<void>
  onDeleteScenario: (scenarioId: string) => Promise<void>
}

export function SimulationHistoryPanel({
  scenarios,
  runs,
  isMutating,
  onInspectRun,
  onRerunScenario,
  onDeleteScenario,
}: SimulationHistoryPanelProps) {
  if (scenarios.length === 0 && runs.length === 0) {
    return (
      <EmptyState
        icon={History}
        badge="Simulation History"
        title="No scenarios or simulation runs yet"
        description="Build and execute a what-if scenario in the Scenario Builder tab to persist reproducible baseline snapshots."
      />
    )
  }

  return (
    <div className="min-w-0 space-y-5">
      <Card className="min-w-0 overflow-hidden">
        <CardHeader>
          <CardTitle className="text-base">Saved Scenarios ({scenarios.length})</CardTitle>
          <CardDescription>
            Re-run saved configurations against fresh observations without altering historical run
            snapshots. Deleting an executed scenario safely archives it to preserve run &
            comparison provenance.
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Assumptions</TableHead>
                <TableHead>Updated</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {scenarios.map((s) => (
                <TableRow key={s.id}>
                  <TableCell>
                    <p className="font-medium text-slate-100">{s.name}</p>
                    {s.description && (
                      <p className="text-[11px] text-slate-400">{s.description}</p>
                    )}
                  </TableCell>
                  <TableCell>
                    <Badge variant="muted">{s.scenario_type}</Badge>
                  </TableCell>
                  <TableCell>
                    <Badge variant={s.status === 'active' ? 'success' : 'default'}>
                      {s.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono text-xs">{s.assumptions.length}</TableCell>
                  <TableCell className="font-mono text-xs text-slate-400">
                    {formatTimestamp(s.updated_at)}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={isMutating}
                        onClick={() => void onRerunScenario(s)}
                      >
                        <Play className="h-3 w-3" aria-hidden="true" />
                        Run
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        disabled={isMutating}
                        aria-label={`Delete scenario ${s.name}`}
                        onClick={() => void onDeleteScenario(s.id)}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-red-400" aria-hidden="true" />
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card className="min-w-0 overflow-hidden">
        <CardHeader>
          <CardTitle className="text-base">Execution Run History ({runs.length})</CardTitle>
          <CardDescription>
            Immutable historical runs pinned to their exact calculation version and inputs.
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Scenario</TableHead>
                <TableHead>Version</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Confidence</TableHead>
                <TableHead>Completed (UTC)</TableHead>
                <TableHead className="text-right">Inspect</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {runs.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>
                    <p className="font-medium text-slate-100">
                      {r.scenario_name || `Run ${r.id.slice(0, 8)}`}
                    </p>
                    <p className="text-[11px] text-slate-400">{r.scenario_type}</p>
                  </TableCell>
                  <TableCell className="font-mono text-xs">{r.calculation_version}</TableCell>
                  <TableCell>
                    <Badge variant={r.status === 'completed' ? 'success' : 'danger'}>
                      {r.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono text-xs">
                    {r.confidence_score !== null
                      ? `${(r.confidence_score * 100).toFixed(0)}% (${r.confidence_tier})`
                      : '—'}
                  </TableCell>
                  <TableCell className="font-mono text-xs text-slate-400">
                    {formatTimestamp(r.completed_at || r.created_at)}
                  </TableCell>
                  <TableCell className="text-right">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => onInspectRun(r.id)}
                    >
                      Inspect Results
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
