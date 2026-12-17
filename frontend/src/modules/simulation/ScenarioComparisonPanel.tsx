import { useState } from 'react'
import { AlertTriangle, GitCompare } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import type { SimulationComparison, SimulationRun } from '@/types/simulation'

interface ScenarioComparisonPanelProps {
  organizationId?: string
  runs: SimulationRun[]
  comparisons: SimulationComparison[]
  isCreating: boolean
  errorMessage: string | null
  onCreateComparison: (input: {
    organizationId: string
    name: string
    runIds: string[]
  }) => Promise<void>
}

export function ScenarioComparisonPanel({
  organizationId,
  runs,
  comparisons,
  isCreating,
  errorMessage,
  onCreateComparison,
}: ScenarioComparisonPanelProps) {
  const completedRuns = runs.filter((r) => r.status === 'completed')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [name, setName] = useState('')
  const [activeCompId, setActiveCompId] = useState<string | null>(null)
  const [localErr, setLocalErr] = useState<string | null>(null)

  const toggleRun = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length < 6 ? [...prev, id] : prev,
    )
  }

  const handleCompare = async () => {
    setLocalErr(null)
    if (!organizationId) return
    if (selectedIds.length < 2) {
      setLocalErr('Select at least 2 completed simulation runs to compare.')
      return
    }
    if (name.trim().length < 2) {
      setLocalErr('Provide a comparison title (min 2 characters).')
      return
    }
    await onCreateComparison({
      organizationId,
      name: name.trim(),
      runIds: selectedIds,
    })
    setName('')
  }

  const activeComp =
    comparisons.find((c) => c.id === activeCompId) || (comparisons.length > 0 ? comparisons[0] : null)

  if (completedRuns.length < 2 && comparisons.length === 0) {
    return (
      <EmptyState
        icon={GitCompare}
        badge="Scenario Comparison"
        title="Need at least 2 completed simulation runs"
        description="Execute two comparable scenarios in a consistent currency to build a side-by-side decision comparison."
      />
    )
  }

  return (
    <div className="min-w-0 space-y-5">
      <Card className="min-w-0">
        <CardHeader>
          <CardTitle className="text-base">Compare Saved Simulation Runs</CardTitle>
          <CardDescription>
            Validate currency and baseline alignment across two or more persisted runs.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {(localErr || errorMessage) && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded border border-red-500/40 bg-red-950/30 p-2.5 text-xs text-red-200"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" aria-hidden="true" />
              <span>{localErr || errorMessage}</span>
            </div>
          )}

          <div className="grid gap-3 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="comp-name">Comparison Title</Label>
              <Input
                id="comp-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g., Price Match vs 15% Discount Campaign"
              />
            </div>
            <div className="flex items-end">
              <Button type="button" disabled={isCreating} onClick={() => void handleCompare()}>
                <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
                {isCreating ? 'Comparing...' : `Create Comparison (${selectedIds.length} selected)`}
              </Button>
            </div>
          </div>

          <div className="grid gap-2 md:grid-cols-2">
            {completedRuns.map((r) => {
              const checked = selectedIds.includes(r.id)
              const curr = r.baseline_snapshot.target_currency || r.baseline_snapshot.observed_currency
              return (
                <label
                  key={r.id}
                  className="flex cursor-pointer items-center justify-between gap-2 rounded border border-border bg-[#0b1220] px-3 py-2 text-xs hover:border-blue-500/40"
                >
                  <div className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleRun(r.id)}
                      aria-label={`Select run ${r.scenario_name || r.id}`}
                    />
                    <span className="font-medium text-slate-100">
                      {r.scenario_name || `Run ${r.id.slice(0, 8)}`}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Badge variant="muted">{r.scenario_type}</Badge>
                    {curr && <Badge variant="default">{curr}</Badge>}
                  </div>
                </label>
              )
            })}
          </div>
        </CardContent>
      </Card>

      {activeComp && (
        <Card className="min-w-0 overflow-hidden">
          <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle className="text-base">{activeComp.name}</CardTitle>
              <CardDescription>{activeComp.methodology}</CardDescription>
            </div>
            {comparisons.length > 1 && (
              <div className="flex flex-wrap gap-1.5">
                {comparisons.slice(0, 5).map((c) => (
                  <Button
                    key={c.id}
                    type="button"
                    size="sm"
                    variant={c.id === activeComp.id ? 'default' : 'outline'}
                    onClick={() => setActiveCompId(c.id)}
                  >
                    {c.name.slice(0, 24)}
                  </Button>
                ))}
              </div>
            )}
          </CardHeader>
          <CardContent className="space-y-4 overflow-x-auto">
            {activeComp.comparability_warnings.length > 0 && (
              <div className="rounded border border-amber-500/40 bg-amber-950/20 p-3 text-xs text-amber-200">
                {activeComp.comparability_warnings.map((w) => (
                  <p key={w}>• {w}</p>
                ))}
              </div>
            )}

            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Scenario</TableHead>
                  <TableHead>Currency</TableHead>
                  <TableHead>Baseline</TableHead>
                  <TableHead>Simulated Primary</TableHead>
                  <TableHead>Delta (%)</TableHead>
                  <TableHead>Confidence</TableHead>
                  <TableHead>Key Assumptions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {activeComp.rows.map((row) => (
                  <TableRow key={row.simulation_run_id}>
                    <TableCell>
                      <p className="font-medium text-slate-100">{row.scenario_name}</p>
                      <p className="text-[11px] text-slate-400">{row.scenario_type}</p>
                    </TableCell>
                    <TableCell className="font-mono text-xs">{row.currency || '—'}</TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {row.baseline_price || '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-100">
                      {row.simulated_primary_value || '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-blue-300">
                      {row.primary_delta ?? '—'}{' '}
                      {row.primary_pct_delta ? `(${row.primary_pct_delta}%)` : ''}
                    </TableCell>
                    <TableCell>
                      {row.confidence_score !== null ? (
                        <Badge variant="muted">
                          {(row.confidence_score * 100).toFixed(0)}% {row.confidence_tier}
                        </Badge>
                      ) : (
                        '—'
                      )}
                    </TableCell>
                    <TableCell className="text-[11px] text-slate-400">
                      {row.key_assumptions.join(', ') || 'None'}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
