import { Percent, PackageCheck } from 'lucide-react'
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
import { useAvailabilityTrends, useDiscountTrends } from '@/hooks/useForecasting'
import { EligibilityBadge } from '@/modules/forecasting/ForecastBadges'

export function DiscountIntelligenceModule() {
  const { activeOrganization } = useAuth()
  const discQuery = useDiscountTrends(activeOrganization?.id)
  const availQuery = useAvailabilityTrends(activeOrganization?.id)

  if (discQuery.isLoading || availQuery.isLoading) {
    return <LoadingState label="Analyzing discount & availability history..." />
  }
  if (discQuery.isError) {
    return (
      <ErrorBanner
        message={discQuery.error?.message || 'Failed to load discount trends'}
        onRetry={() => void discQuery.refetch()}
      />
    )
  }

  const disc = discQuery.data
  const avail = availQuery.data

  if (!disc || disc.total_observations === 0) {
    return (
      <EmptyState
        icon={Percent}
        title="No discount or availability observations recorded"
        description="Historical observations with regular price baselines are needed to quantify discount frequency."
      />
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Observations</CardDescription>
            <CardTitle className="text-2xl">{disc.total_observations}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Discounted Records</CardDescription>
            <CardTitle className="text-2xl">{disc.discounted_observations}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Observed Frequency</CardDescription>
            <CardTitle className="text-2xl">
              {disc.discount_frequency_pct !== null ? `${disc.discount_frequency_pct}%` : '—'}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Max / Avg Discount</CardDescription>
            <CardTitle className="text-2xl">
              {disc.max_discount_pct !== null
                ? `${disc.max_discount_pct}% / ${disc.avg_discount_pct}%`
                : 'None Observed'}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Percent className="h-4 w-4 text-blue-400" />
            Verified Promotional & Discount Patterns
          </CardTitle>
          <CardDescription>
            Status: {disc.status}. Discounts are counted strictly when original reference price exceeds sale price.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {disc.limitations.map((l, idx) => (
            <p key={idx} className="rounded border border-amber-500/20 bg-amber-500/10 p-2.5 text-xs text-amber-200">
              {l}
            </p>
          ))}
          {disc.items.length > 0 && (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Product</TableHead>
                    <TableHead>Currency</TableHead>
                    <TableHead>Discounted / Total</TableHead>
                    <TableHead>Frequency</TableHead>
                    <TableHead>Avg Discount</TableHead>
                    <TableHead>Max Discount</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {disc.items.map((it) => (
                    <TableRow key={it.product_id}>
                      <TableCell className="font-medium text-slate-100">{it.product_title}</TableCell>
                      <TableCell>{it.currency_code}</TableCell>
                      <TableCell>
                        {it.discounted_count} / {it.observation_count}
                      </TableCell>
                      <TableCell>{it.discount_frequency_pct}%</TableCell>
                      <TableCell>{it.avg_discount_pct}%</TableCell>
                      <TableCell>{it.max_discount_pct}%</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      {avail && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <PackageCheck className="h-4 w-4 text-emerald-400" />
                Descriptive Availability Trends
              </CardTitle>
              <EligibilityBadge status={avail.forecast_status} />
            </div>
            <CardDescription>
              Known availability samples: {avail.known_availability_count} / {avail.total_observations}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {avail.limitations.map((l, idx) => (
              <p key={idx} className="text-xs text-slate-400">
                {l}
              </p>
            ))}
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Product</TableHead>
                    <TableHead>Latest State</TableHead>
                    <TableHead>Distinct Days</TableHead>
                    <TableHead>Transitions</TableHead>
                    <TableHead>Freshness</TableHead>
                    <TableHead>Forecast Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {avail.items.slice(0, 15).map((it) => (
                    <TableRow key={it.product_id}>
                      <TableCell className="font-medium text-slate-100">{it.product_title}</TableCell>
                      <TableCell>
                        <Badge variant="muted">{it.latest_availability ?? 'unknown'}</Badge>
                      </TableCell>
                      <TableCell>{it.distinct_days}</TableCell>
                      <TableCell>{it.state_transitions}</TableCell>
                      <TableCell>{it.freshness}</TableCell>
                      <TableCell>
                        <EligibilityBadge status={it.forecast_status} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
