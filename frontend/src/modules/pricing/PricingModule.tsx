import { useState } from 'react'
import { Link } from 'react-router-dom'
import { DollarSign, TrendingUp } from 'lucide-react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { DataQualityBadge } from '@/components/StatusBadge'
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
import { useProductPrices, useProducts } from '@/hooks/useCollections'
import { useMarkets } from '@/hooks/useMarkets'
import { formatTimestamp } from '@/lib/utils'

export function PricingModule() {
  const { activeOrganization } = useAuth()
  const marketsQuery = useMarkets()
  const productsQuery = useProducts({ organizationId: activeOrganization?.id })

  const [selectedMarketId, setSelectedMarketId] = useState('all')
  const [selectedProductId, setSelectedProductId] = useState<string>('')

  const markets = marketsQuery.data ?? []
  const products = productsQuery.data ?? []
  const effectiveProductId = selectedProductId || products[0]?.id || null

  const pricesQuery = useProductPrices(
    effectiveProductId,
    selectedMarketId === 'all' ? undefined : selectedMarketId,
  )

  if (productsQuery.isLoading) {
    return <LoadingState label="Loading price intelligence..." />
  }

  if (productsQuery.isError) {
    return (
      <ErrorBanner
        message={productsQuery.error?.message || 'Unable to load pricing products'}
        onRetry={() => void productsQuery.refetch()}
      />
    )
  }

  const prices = pricesQuery.data ?? []
  const chartData = [...prices]
    .reverse()
    .map((obs) => ({
      date: obs.observed_at.slice(0, 10),
      price: Number(obs.price_amount),
      currency: obs.currency_code,
      market: obs.market_code ?? '—',
    }))

  const countryComparison = Array.from(
    prices.reduce((map, obs) => {
      const key = `${obs.market_code ?? 'Unknown'}-${obs.currency_code}`
      if (!map.has(key)) {
        map.set(key, obs)
      }
      return map
    }, new Map<string, (typeof prices)[number]>()),
  ).map(([, obs]) => obs)

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <Select
            value={effectiveProductId ?? 'none'}
            onValueChange={(value) => setSelectedProductId(value === 'none' ? '' : value)}
            disabled={products.length === 0}
          >
            <SelectTrigger className="w-full sm:w-72" aria-label="Select product">
              <SelectValue placeholder="No collected products" />
            </SelectTrigger>
            <SelectContent>
              {products.length === 0 ? (
                <SelectItem value="none">No collected products</SelectItem>
              ) : (
                products.map((product) => (
                  <SelectItem key={product.id} value={product.id}>
                    {product.title}
                  </SelectItem>
                ))
              )}
            </SelectContent>
          </Select>

          <Select value={selectedMarketId} onValueChange={setSelectedMarketId}>
            <SelectTrigger className="w-full sm:w-60" aria-label="Select pricing market">
              <SelectValue placeholder="All markets" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Markets</SelectItem>
              {markets.map((market) => (
                <SelectItem key={market.id} value={market.id}>
                  {market.code} · {market.currency_code} ({market.name})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <Button asChild variant="outline" size="sm">
          <Link to="/markets">Manage Market Currencies</Link>
        </Button>
      </div>

      {countryComparison.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {countryComparison.map((obs) => (
            <Card key={obs.id}>
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs text-slate-400">
                    {obs.market_code ?? 'Market'}
                  </span>
                  <Badge variant="default">{obs.currency_code}</Badge>
                </div>
                <p className="mt-2 font-mono text-xl font-semibold text-slate-100 tabular-nums">
                  {Number(obs.price_amount).toFixed(2)} {obs.currency_code}
                </p>
                <p className="mt-1 text-[11px] text-slate-400">
                  Observed {formatTimestamp(obs.observed_at)}
                </p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Historical Price Trajectory</CardTitle>
          <CardDescription>
            Append-only price observations preserving original source currency without fabricated FX
            rates
          </CardDescription>
        </CardHeader>
        <CardContent>
          {prices.length === 0 ? (
            <EmptyState
              icon={TrendingUp}
              badge="No Telemetry"
              title="Price history series has not been collected yet"
              description="Run a collection job in the Research Workspace to record historical and current regional price observations."
            />
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 8, right: 16, left: -12, bottom: 0 }}>
                  <CartesianGrid stroke="#1f2d45" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="date" stroke="#94a3b8" fontSize={12} tickLine={false} />
                  <YAxis stroke="#94a3b8" fontSize={12} tickLine={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #1f2d45',
                      borderRadius: '6px',
                      color: '#f1f5f9',
                      fontSize: '12px',
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="price"
                    stroke="#3b82f6"
                    strokeWidth={2}
                    dot={{ r: 3, fill: '#3b82f6' }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0">
          {prices.length === 0 ? (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Market</TableHead>
                    <TableHead>Observed Price</TableHead>
                    <TableHead>Original Currency</TableHead>
                    <TableHead>FX Conversion</TableHead>
                    <TableHead>Quality</TableHead>
                    <TableHead>Observed At</TableHead>
                  </TableRow>
                </TableHeader>
              </Table>
              <div className="p-5">
                <EmptyState
                  icon={DollarSign}
                  title="No price observations recorded yet"
                  description="Historical observations appear here once collected products include monetary offers."
                />
              </div>
            </>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Market</TableHead>
                  <TableHead>Price</TableHead>
                  <TableHead>Currency</TableHead>
                  <TableHead>Conversion Status</TableHead>
                  <TableHead>Quality</TableHead>
                  <TableHead>Observed At</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {prices.map((obs) => (
                  <TableRow key={obs.id}>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {obs.market_code ?? '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs font-semibold text-slate-100 tabular-nums">
                      {Number(obs.price_amount).toFixed(2)}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-blue-300">
                      {obs.currency_code}
                    </TableCell>
                    <TableCell>
                      <Badge variant={obs.conversion_status === 'native' ? 'muted' : 'warning'}>
                        {obs.conversion_status}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      <DataQualityBadge status={obs.data_quality_status} />
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                      {formatTimestamp(obs.observed_at)}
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
