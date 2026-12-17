import { useState } from 'react'
import { AlertTriangle, Download, FileJson, ShieldCheck, Sliders, Sparkles } from 'lucide-react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { FxProvenanceDetails } from '@/components/FxProvenanceDetails'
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatTimestamp } from '@/lib/utils'
import { simulationService } from '@/services/simulationService'
import type {
  SensitivityAnalysisResponse,
  SensitivityParameterKey,
  SimulationRun,
  SimulationValueStatus,
} from '@/types/simulation'

const STATUS_BADGE: Record<SimulationValueStatus, 'success' | 'default' | 'muted'> = {
  calculated: 'success',
  assumption_based: 'default',
  unavailable: 'muted',
}

interface SimulationResultsPanelProps {
  run: SimulationRun
  sensitivityData: SensitivityAnalysisResponse | null
  isRunningSensitivity: boolean
  sensitivityError: string | null
  onRunSensitivity: (input: {
    runId: string
    parameterKey: SensitivityParameterKey
    minValue: string
    maxValue: string
    step: string
  }) => Promise<void>
}

export function SimulationResultsPanel({
  run,
  sensitivityData,
  isRunningSensitivity,
  sensitivityError,
  onRunSensitivity,
}: SimulationResultsPanelProps) {
  const [paramKey, setParamKey] = useState<SensitivityParameterKey>('price_change_pct')
  const [minVal, setMinVal] = useState('-20')
  const [maxVal, setMaxVal] = useState('20')
  const [stepVal, setStepVal] = useState('10')
  const [exportErr, setExportErr] = useState<string | null>(null)
  const [exportBusy, setExportBusy] = useState(false)

  const handleExport = async (format: 'pdf' | 'json') => {
    setExportErr(null)
    setExportBusy(true)
    try {
      await simulationService.downloadRun({
        runId: run.id,
        organizationId: run.organization_id,
        format,
      })
    } catch (err) {
      setExportErr(err instanceof Error ? err.message : 'Export failed.')
    } finally {
      setExportBusy(false)
    }
  }

  const bl = run.baseline_snapshot
  const chartData = (sensitivityData?.points ?? [])
    .filter((p) => p.simulated_value !== null)
    .map((p) => ({
      param: p.parameter_value,
      value: Number(p.simulated_value),
    }))

  return (
    <div className="space-y-5">
      {/* Run Banner & Export Controls */}
      <Card className="border-blue-500/30 bg-[#0d1628]">
        <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="default">{run.calculation_version}</Badge>
              <Badge variant={run.status === 'completed' ? 'success' : 'danger'}>
                {run.status}
              </Badge>
              {run.confidence_score !== null && (
                <Badge variant="muted">
                  Confidence {(run.confidence_score * 100).toFixed(0)}% ({run.confidence_tier})
                </Badge>
              )}
              <span className="font-mono text-xs text-slate-400">
                {formatTimestamp(run.completed_at || run.created_at)}
              </span>
            </div>
            <p className="text-sm font-medium text-slate-100">
              {run.scenario_name || `Run ${run.id.slice(0, 8)}`}
            </p>
            <p className="text-xs text-slate-400">
              Conditional decision support only: hypothetical outcomes depend strictly on observed
              inputs and stated assumptions, never guaranteed market demand.
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={exportBusy}
              onClick={() => void handleExport('json')}
            >
              <FileJson className="h-3.5 w-3.5" aria-hidden="true" />
              Export JSON
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={exportBusy}
              onClick={() => void handleExport('pdf')}
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Export PDF
            </Button>
          </div>
        </CardContent>
      </Card>

      {exportErr && (
        <p className="text-xs text-red-400" role="alert">
          {exportErr}
        </p>
      )}

      {/* Warnings Bar */}
      {run.warnings.length > 0 && (
        <Card className="border-amber-500/40 bg-amber-950/20">
          <CardContent className="flex flex-wrap items-center gap-2 p-3 text-xs text-amber-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" aria-hidden="true" />
            <span className="font-medium">Confidence Warnings:</span>
            {run.warnings.map((w) => (
              <Badge key={w} variant="warning">
                {w}
              </Badge>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Observed Facts vs User Assumptions */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-400" aria-hidden="true" />
              Observed Historical Baseline Facts
            </CardTitle>
            <CardDescription>Immutable telemetry grounded in collected evidence</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <div className="flex justify-between gap-4 border-b border-border/50 pb-1">
              <span className="text-slate-400">Product</span>
              <span className="text-slate-100">{bl.product_title || 'Workspace Cohort'}</span>
            </div>
            <div className="flex justify-between gap-4 border-b border-border/50 pb-1">
              <span className="text-slate-400">Observed Price</span>
              <span className="font-mono text-emerald-300">
                {bl.observed_price ? `${bl.observed_price} ${bl.observed_currency ?? ''}` : 'Unavailable'}
              </span>
            </div>
            <div className="flex justify-between gap-4 border-b border-border/50 pb-1">
              <span className="text-slate-400">Normalized Peer Median ({bl.validated_peer_count} peers)</span>
              <span className="font-mono text-slate-200">
                {bl.peer_median_price ? `${bl.peer_median_price} ${bl.peer_currency ?? ''}` : 'Unavailable'}
              </span>
            </div>
            <div className="flex justify-between gap-4 border-b border-border/50 pb-1">
              <span className="text-slate-400">Data Freshness / Match</span>
              <span className="text-slate-200">
                {bl.data_freshness} · {bl.is_validated_match ? 'Validated SKU/GTIN Match' : 'Unverified / Cohort Fallback'}
              </span>
            </div>
            {run.fx_provenance.map((fx, i) => (
              <FxProvenanceDetails
                key={`${fx.original_currency}-${fx.target_currency}-${i}`}
                originalPrice={fx.original_amount}
                originalCurrency={fx.original_currency}
                convertedPrice={fx.converted_amount}
                targetCurrency={fx.target_currency}
                exchangeRate={fx.exchange_rate}
                exchangeRateDate={fx.observation_date}
                exchangeRateTimestamp={fx.rate_timestamp}
                fxSource={fx.fx_source}
                rateType={fx.rate_type}
                providerKey={fx.provider_key}
                unavailableReason={fx.unavailable_reason}
                compactLabel={`FX: ${fx.fx_source ?? fx.original_currency} (${fx.fallback_policy})`}
              />
            ))}
          </CardContent>
        </Card>

        <Card className="min-w-0">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Attributed Assumptions Used</CardTitle>
            <CardDescription>Explicit separation of user inputs vs observed values</CardDescription>
          </CardHeader>
          <CardContent>
            {run.assumptions_snapshot.length === 0 ? (
              <p className="text-xs text-slate-400">No explicit parameters recorded.</p>
            ) : (
              <div className="space-y-1.5 text-xs">
                {run.assumptions_snapshot.map((a) => (
                  <div
                    key={a.assumption_key}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-border/50 bg-[#0b1220] px-2.5 py-1.5"
                  >
                    <div className="min-w-0 flex-1">
                      <span className="font-mono break-all text-slate-200">{a.assumption_key}</span>
                      <p className="break-all text-[11px] text-slate-500">{a.source_reference || 'user_input'}</p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <span className="font-mono text-blue-300">
                        {a.assumption_value} {a.currency || a.unit || ''}
                      </span>
                      <Badge variant={a.source_type === 'observed_data' ? 'success' : 'muted'}>
                        {a.source_type}
                      </Badge>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Deterministic Calculation Results */}
      <Card className="min-w-0 overflow-hidden">
        <CardHeader>
          <CardTitle className="text-base">Deterministic Calculation Metrics</CardTitle>
          <CardDescription>
            Decimal-accurate outputs preserving exact formulas, rounding rules, and missing-data
            guards.
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Metric</TableHead>
                <TableHead>Baseline</TableHead>
                <TableHead>Simulated</TableHead>
                <TableHead>Difference (%)</TableHead>
                <TableHead>Status & Formula</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {run.results.map((m) => {
                const unitLbl = m.currency || (m.unit === 'percent' ? '%' : m.unit) || ''
                return (
                  <TableRow key={m.metric_key}>
                    <TableCell>
                      <p className="font-medium text-slate-100">{m.metric_label}</p>
                      <p className="text-[11px] text-slate-400">{m.methodology}</p>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {m.baseline_value !== null ? `${m.baseline_value} ${unitLbl}` : '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-100">
                      {m.simulated_value !== null
                        ? `${m.simulated_value} ${unitLbl}`
                        : m.display_value || 'Unavailable'}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-blue-300">
                      {m.difference_value !== null || m.percentage_difference !== null ? (
                        <>
                          {m.difference_value ?? '—'}{' '}
                          {m.percentage_difference ? `(${m.percentage_difference}%)` : ''}
                        </>
                      ) : (
                        m.display_value && m.simulated_value !== null ? m.display_value : '—'
                      )}
                    </TableCell>
                    <TableCell>
                      <div className="space-y-1">
                        <Badge variant={STATUS_BADGE[m.value_status]}>{m.value_status}</Badge>
                        <p className="font-mono text-[10px] text-slate-500">
                          {m.formula_id} · {m.rounding_policy}
                        </p>
                      </div>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Deterministic Sensitivity Analysis */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <Sliders className="h-4 w-4 text-blue-400" aria-hidden="true" />
            Configurable Sensitivity Sweep
          </CardTitle>
          <CardDescription>
            Vary one supported parameter across configurable bounds to inspect deterministic outcome
            spreads.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 md:grid-cols-5">
            <div className="space-y-1 md:col-span-2">
              <Label>Sweep Variable</Label>
              <Select
                value={paramKey}
                onValueChange={(v) => setParamKey(v as SensitivityParameterKey)}
              >
                <SelectTrigger aria-label="Select sensitivity variable">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="price_change_pct">Price Change (%)</SelectItem>
                  <SelectItem value="discount_percentage">Discount Percentage (%)</SelectItem>
                  <SelectItem value="competitor_delta_pct">Competitor Price Shift (%)</SelectItem>
                  <SelectItem value="fx_rate_shock_pct">FX Rate Shock (%)</SelectItem>
                  <SelectItem value="shipping_cost_delta">Shipping Cost Delta</SelectItem>
                  <SelectItem value="unit_cost_delta">Unit Cost Delta</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="sens-min">Min</Label>
              <Input id="sens-min" value={minVal} onChange={(e) => setMinVal(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="sens-max">Max</Label>
              <Input id="sens-max" value={maxVal} onChange={(e) => setMaxVal(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="sens-step">Step</Label>
              <div className="flex gap-2">
                <Input id="sens-step" value={stepVal} onChange={(e) => setStepVal(e.target.value)} />
                <Button
                  type="button"
                  size="sm"
                  disabled={isRunningSensitivity}
                  onClick={() =>
                    void onRunSensitivity({
                      runId: run.id,
                      parameterKey: paramKey,
                      minValue: minVal,
                      maxValue: maxVal,
                      step: stepVal,
                    })
                  }
                >
                  {isRunningSensitivity ? 'Sweeping...' : 'Run Sweep'}
                </Button>
              </div>
            </div>
          </div>

          {sensitivityError && (
            <p className="text-xs text-red-400" role="alert">
              {sensitivityError}
            </p>
          )}

          {sensitivityData && (
            <div className="space-y-4">
              <p className="text-xs text-slate-400">{sensitivityData.disclaimer}</p>
              {chartData.length > 0 && (
                <div className="h-56 w-full rounded border border-border bg-[#0a111f] p-3">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="param" stroke="#94a3b8" fontSize={11} />
                      <YAxis stroke="#94a3b8" fontSize={11} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          borderColor: '#334155',
                          fontSize: '12px',
                        }}
                      />
                      <Line
                        type="monotone"
                        dataKey="value"
                        stroke="#60a5fa"
                        strokeWidth={2}
                        dot={{ r: 3 }}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
              {sensitivityData.ranked_drivers.length > 0 && (
                <div className="grid gap-2 sm:grid-cols-3">
                  {sensitivityData.ranked_drivers.map((d) => (
                    <div
                      key={d.parameter_key}
                      className="rounded border border-border bg-[#0c1424] p-3 text-xs"
                    >
                      <p className="font-mono text-slate-300">{d.parameter_key}</p>
                      <p className="mt-1 font-mono text-sm text-blue-300">
                        Span: {d.impact_span} {d.currency || d.unit || ''}
                      </p>
                      <p className="text-[11px] text-slate-500">
                        Range {d.min_outcome} to {d.max_outcome}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* AI / Deterministic Interpretation */}
      {run.ai_interpretation && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-blue-400" aria-hidden="true" />
              Strategic Simulation Narrative
              <Badge variant={run.ai_interpretation.ai_used ? 'default' : 'muted'}>
                {run.ai_interpretation.ai_used
                  ? `AI Assisted · ${run.ai_interpretation.ai_provider}`
                  : '100% Deterministic Explanation'}
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs text-slate-300">
            <p className="text-sm text-slate-100">{run.ai_interpretation.summary}</p>
            {run.ai_interpretation.fallback_note && (
              <p className="text-amber-300/90">{run.ai_interpretation.fallback_note}</p>
            )}
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <p className="font-semibold text-slate-200 mb-1">Key Drivers</p>
                <ul className="list-disc pl-4 space-y-0.5 text-slate-400">
                  {run.ai_interpretation.key_drivers.map((k, idx) => (
                    <li key={idx}>{k}</li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="font-semibold text-slate-200 mb-1">Evidence Gaps & Limitations</p>
                <ul className="list-disc pl-4 space-y-0.5 text-slate-400">
                  {run.ai_interpretation.evidence_gaps.map((g, idx) => (
                    <li key={idx}>{g}</li>
                  ))}
                </ul>
              </div>
            </div>
            <p className="border-t border-border/60 pt-2 text-[11px] text-slate-500">
              {run.ai_interpretation.disclaimer}
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
