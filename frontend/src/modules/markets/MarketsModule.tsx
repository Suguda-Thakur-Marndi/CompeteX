import { useState } from 'react'
import type { FormEvent } from 'react'
import { Globe, Plus } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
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
  DialogTrigger,
} from '@/components/ui/dialog'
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
import { useCreateMarket, useMarkets, useUpdateMarket } from '@/hooks/useMarkets'

export function MarketsModule() {
  const marketsQuery = useMarkets()
  const createMarket = useCreateMarket()
  const updateMarket = useUpdateMarket()

  const [isDialogOpen, setIsDialogOpen] = useState(false)
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [countryCode, setCountryCode] = useState('')
  const [currencyCode, setCurrencyCode] = useState('')
  const [region, setRegion] = useState('')
  const [marketplaceDomain, setMarketplaceDomain] = useState('')
  const [formError, setFormError] = useState<string | null>(null)

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault()
    setFormError(null)
    try {
      await createMarket.mutateAsync({
        code,
        name,
        country_code: countryCode,
        currency_code: currencyCode,
        region,
        marketplace_domain: marketplaceDomain || null,
        is_active: true,
      })
      setCode('')
      setName('')
      setCountryCode('')
      setCurrencyCode('')
      setRegion('')
      setMarketplaceDomain('')
      setIsDialogOpen(false)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to register market')
    }
  }

  if (marketsQuery.isLoading) {
    return <LoadingState label="Loading configured global markets..." />
  }

  if (marketsQuery.isError) {
    return (
      <ErrorBanner
        message={marketsQuery.error?.message || 'Unable to load markets'}
        onRetry={() => void marketsQuery.refetch()}
      />
    )
  }

  const markets = marketsQuery.data ?? []
  const regionTotals = Array.from(
    markets.reduce((acc, market) => {
      acc.set(market.region, (acc.get(market.region) ?? 0) + 1)
      return acc
    }, new Map<string, number>()),
  ).map(([regionName, count]) => ({ region: regionName, count }))

  return (
    <div className="space-y-6">
      <div className="flex justify-end">
        <Dialog open={isDialogOpen} onOpenChange={setIsDialogOpen}>
          <DialogTrigger asChild>
            <Button type="button">
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add Market
            </Button>
          </DialogTrigger>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Register Global Market</DialogTitle>
              <DialogDescription>
                Add a target regional e-commerce market and currency configuration.
              </DialogDescription>
            </DialogHeader>
            <form onSubmit={handleSubmit} className="space-y-4">
              {formError && <ErrorBanner title="Market error" message={formError} />}
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="market-code">Market Code</Label>
                  <Input
                    id="market-code"
                    required
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    placeholder="US"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="market-name">Market Name</Label>
                  <Input
                    id="market-name"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="United States"
                  />
                </div>
              </div>
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-1.5">
                  <Label htmlFor="market-country">Country ISO</Label>
                  <Input
                    id="market-country"
                    required
                    maxLength={3}
                    value={countryCode}
                    onChange={(e) => setCountryCode(e.target.value)}
                    placeholder="US"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="market-currency">Currency ISO</Label>
                  <Input
                    id="market-currency"
                    required
                    maxLength={3}
                    value={currencyCode}
                    onChange={(e) => setCurrencyCode(e.target.value)}
                    placeholder="USD"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="market-region">Region</Label>
                  <Input
                    id="market-region"
                    required
                    value={region}
                    onChange={(e) => setRegion(e.target.value)}
                    placeholder="North America"
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="market-domain">Reference Marketplace Domain (Optional)</Label>
                <Input
                  id="market-domain"
                  value={marketplaceDomain}
                  onChange={(e) => setMarketplaceDomain(e.target.value)}
                  placeholder="amazon.com"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setIsDialogOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={createMarket.isPending}>
                  {createMarket.isPending ? 'Saving...' : 'Save Market'}
                </Button>
              </div>
            </form>
          </DialogContent>
        </Dialog>
      </div>

      {markets.length === 0 ? (
        <EmptyState
          icon={Globe}
          title="No global markets configured yet"
          description="Register target regional markets (country, currency, and marketplace metadata) to associate them with research projects."
          action={
            <Button type="button" onClick={() => setIsDialogOpen(true)}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Register First Market
            </Button>
          }
        />
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Configured Markets by Region</CardTitle>
              <CardDescription>
                Active geographic market definitions stored in PostgreSQL
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={regionTotals} margin={{ top: 8, right: 16, left: -12, bottom: 0 }}>
                    <CartesianGrid stroke="#1f2d45" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="region"
                      stroke="#94a3b8"
                      fontSize={12}
                      tickLine={false}
                      axisLine={false}
                    />
                    <YAxis
                      allowDecimals={false}
                      stroke="#94a3b8"
                      fontSize={12}
                      tickLine={false}
                      axisLine={false}
                    />
                    <Tooltip
                      cursor={{ fill: 'rgba(59, 130, 246, 0.08)' }}
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #1f2d45',
                        borderRadius: '6px',
                        color: '#f1f5f9',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="count" name="Markets" fill="#0ea5e9" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Code</TableHead>
                    <TableHead>Market</TableHead>
                    <TableHead>Region</TableHead>
                    <TableHead>Currency</TableHead>
                    <TableHead>Domain</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {markets.map((market) => (
                    <TableRow key={market.id}>
                      <TableCell className="font-mono text-xs font-semibold text-blue-300">
                        {market.code}
                      </TableCell>
                      <TableCell className="font-medium text-slate-100">{market.name}</TableCell>
                      <TableCell className="text-slate-300">{market.region}</TableCell>
                      <TableCell className="font-mono text-xs text-slate-300">
                        {market.currency_code}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-400">
                        {market.marketplace_domain || '—'}
                      </TableCell>
                      <TableCell>
                        <Badge variant={market.is_active ? 'success' : 'muted'}>
                          {market.is_active ? 'Active' : 'Paused'}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            updateMarket.mutate({
                              marketId: market.id,
                              payload: { is_active: !market.is_active },
                            })
                          }
                        >
                          {market.is_active ? 'Pause' : 'Activate'}
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
