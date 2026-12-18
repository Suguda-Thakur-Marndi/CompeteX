import { Compass } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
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
import { useCompetitorTrends } from '@/hooks/useForecasting'
import { EligibilityBadge } from '@/modules/forecasting/ForecastBadges'

export function CompetitorForecastModule() {
  const { activeOrganization } = useAuth()
  const query = useCompetitorTrends(activeOrganization?.id)

  if (query.isLoading) return <LoadingState label="Analyzing competitor pricing trends..." />
  if (query.isError) {
    return (
      <ErrorBanner
        message={query.error?.message || 'Failed to load competitor trends'}
        onRetry={() => void query.refetch()}
      />
    )
  }

  const data = query.data
  if (!data || data.competitors.length === 0) {
    return (
      <EmptyState
        icon={Compass}
        title="No competitor price trends observed"
        description="Run competitor research or connector syncs to observe multi-merchant pricing movements."
      />
    )
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Competitor Price Stability & Movement Trends</CardTitle>
          <CardDescription>
            {data.methodology} Validated equivalent match groups: {data.validated_match_groups_count}.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Competitor</TableHead>
                  <TableHead>Currency</TableHead>
                  <TableHead>Products</TableHead>
                  <TableHead>Distinct Days</TableHead>
                  <TableHead>Avg Price</TableHead>
                  <TableHead>Volatility</TableHead>
                  <TableHead>Direction</TableHead>
                  <TableHead>Forecast Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.competitors.map((c, idx) => (
                  <TableRow key={`${c.competitor_name}-${c.currency_code}-${idx}`}>
                    <TableCell className="font-medium text-slate-100">
                      {c.competitor_name}
                    </TableCell>
                    <TableCell>{c.currency_code}</TableCell>
                    <TableCell>{c.product_count}</TableCell>
                    <TableCell>{c.distinct_days}</TableCell>
                    <TableCell>{c.avg_price.toFixed(2)}</TableCell>
                    <TableCell>
                      {c.volatility_pct !== null ? `${c.volatility_pct}%` : '—'}
                    </TableCell>
                    <TableCell>
                      <Badge variant="muted">{c.trend_direction}</Badge>
                    </TableCell>
                    <TableCell>
                      <EligibilityBadge status={c.forecast_status} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
