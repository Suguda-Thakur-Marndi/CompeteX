import { useState } from 'react'
import { BarChart3, Play } from 'lucide-react'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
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
import { useProducts } from '@/hooks/useCollections'
import {
  useCreateBacktest,
  useForecastBacktests,
  useForecastModels,
} from '@/hooks/useForecasting'
import { ModelValidationBadge } from '@/modules/forecasting/ForecastBadges'

export function ModelPerformanceModule() {
  const { activeOrganization } = useAuth()
  const modelsQuery = useForecastModels(activeOrganization?.id)
  const backtestsQuery = useForecastBacktests(activeOrganization?.id)
  const productsQuery = useProducts({ organizationId: activeOrganization?.id })
  const createBacktest = useCreateBacktest()

  const [selectedProductId, setSelectedProductId] = useState<string>('')
  const products = productsQuery.data ?? []
  const effectiveProductId = selectedProductId || products[0]?.id || undefined

  if (modelsQuery.isLoading || backtestsQuery.isLoading) {
    return <LoadingState label="Loading forecasting model registry and evaluations..." />
  }
  if (modelsQuery.isError) {
    return (
      <ErrorBanner
        message={modelsQuery.error?.message || 'Unable to load model registry'}
        onRetry={() => void modelsQuery.refetch()}
      />
    )
  }

  const models = modelsQuery.data ?? []
  const backtests = backtestsQuery.data ?? []

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <BarChart3 className="h-4 w-4 text-blue-400" />
            Registered Deterministic Forecasting Models
          </CardTitle>
          <CardDescription>
            Models require minimum chronological distinct observations and span before activation.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Model Key</TableHead>
                  <TableHead>Display Name</TableHead>
                  <TableHead>Min Obs / Span</TableHead>
                  <TableHead>Seasonal</TableHead>
                  <TableHead>Validation Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {models.map((m) => (
                  <TableRow key={m.id}>
                    <TableCell className="font-mono text-xs text-slate-100">
                      {m.model_key} ({m.model_version})
                    </TableCell>
                    <TableCell>
                      <p className="font-medium text-slate-100">{m.display_name}</p>
                      <p className="text-xs text-slate-400">{m.description}</p>
                    </TableCell>
                    <TableCell>
                      {m.requires_min_observations} obs / {m.requires_min_span_days}d
                    </TableCell>
                    <TableCell>
                      {m.supports_seasonality ? (
                        <Badge variant="default">m={m.seasonal_period ?? 7}d</Badge>
                      ) : (
                        '—'
                      )}
                    </TableCell>
                    <TableCell>
                      <ModelValidationBadge status={m.validation_status} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle className="text-base">Rolling-Origin Backtesting Evaluations</CardTitle>
            <CardDescription>
              Strict chronological expanding-window evaluation compared against Naive baseline.
            </CardDescription>
          </div>
          {products.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <div className="w-60">
                <Select
                  value={effectiveProductId ?? ''}
                  onValueChange={setSelectedProductId}
                >
                  <SelectTrigger aria-label="Select backtest product">
                    <SelectValue placeholder="Choose product" />
                  </SelectTrigger>
                  <SelectContent>
                    {products.map((p) => (
                      <SelectItem key={p.id} value={p.id}>
                        {p.title}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <Button
                size="sm"
                disabled={createBacktest.isPending || !effectiveProductId || !activeOrganization?.id}
                onClick={() => {
                  if (!activeOrganization?.id || !effectiveProductId) return
                  createBacktest.mutate({
                    organization_id: activeOrganization.id,
                    product_id: effectiveProductId,
                    eval_horizon: 3,
                  })
                }}
              >
                <Play className="mr-1.5 h-3.5 w-3.5" />
                {createBacktest.isPending ? 'Evaluating...' : 'Run Backtest'}
              </Button>
            </div>
          )}
        </CardHeader>
        <CardContent>
          {backtests.length === 0 ? (
            <p className="text-sm text-slate-400">
              No backtest evaluations persisted yet. Run Backtest for a product above to verify MAE/RMSE vs Naive.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Model</TableHead>
                    <TableHead>Folds / Obs</TableHead>
                    <TableHead>MAE (vs Naive)</TableHead>
                    <TableHead>RMSE</TableHead>
                    <TableHead>sMAPE / WAPE</TableHead>
                    <TableHead>PI Cov</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {backtests.slice(0, 25).map((ev) => (
                    <TableRow key={ev.id}>
                      <TableCell className="font-mono text-xs text-slate-100">
                        {ev.model_key}
                      </TableCell>
                      <TableCell>
                        {ev.fold_count} / {ev.observation_count}
                      </TableCell>
                      <TableCell>
                        {ev.mae ?? '—'} {ev.baseline_mae ? `(Naive ${ev.baseline_mae})` : ''}
                      </TableCell>
                      <TableCell>{ev.rmse ?? '—'}</TableCell>
                      <TableCell>
                        {ev.smape ?? '—'}% / {ev.wape ?? '—'}%
                        {ev.mape_note && (
                          <p className="text-[11px] text-amber-300">{ev.mape_note}</p>
                        )}
                      </TableCell>
                      <TableCell>{ev.pi_coverage ?? '—'}</TableCell>
                      <TableCell>
                        <ModelValidationBadge status={ev.validation_status} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
