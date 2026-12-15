import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Boxes, ExternalLink, GitCompare, Package, Search, Tag } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { StatCard } from '@/components/StatCard'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { DataQualityBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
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
import { useProductComparisons } from '@/hooks/useAnalytics'
import { useAuth } from '@/hooks/useAuth'
import { useProductDetail, useProducts } from '@/hooks/useCollections'
import { useMarkets } from '@/hooks/useMarkets'
import { useProjects } from '@/hooks/useProjects'
import { formatTimestamp } from '@/lib/utils'

export function ProductsModule() {
  const { activeOrganization } = useAuth()
  const projectsQuery = useProjects(activeOrganization?.id)
  const marketsQuery = useMarkets()

  const [selectedProjectId, setSelectedProjectId] = useState('all')
  const [selectedMarketId, setSelectedMarketId] = useState('all')
  const [searchTerm, setSearchTerm] = useState('')
  const [selectedProductId, setSelectedProductId] = useState<string | null>(null)
  const [compareIds, setCompareIds] = useState<string[]>([])

  const productsQuery = useProducts({
    organizationId: activeOrganization?.id,
    projectId: selectedProjectId === 'all' ? undefined : selectedProjectId,
    marketId: selectedMarketId === 'all' ? undefined : selectedMarketId,
    search: searchTerm.trim() || undefined,
  })
  const productDetailQuery = useProductDetail(selectedProductId)
  const comparisonQuery = useProductComparisons({
    organizationId: activeOrganization?.id,
    productIds: compareIds.length >= 2 ? compareIds : undefined,
  })

  if (productsQuery.isLoading) {
    return <LoadingState label="Loading collected product intelligence..." />
  }

  if (productsQuery.isError) {
    return (
      <ErrorBanner
        message={productsQuery.error?.message || 'Unable to load collected products'}
        onRetry={() => void productsQuery.refetch()}
      />
    )
  }

  const projects = projectsQuery.data ?? []
  const markets = marketsQuery.data ?? []
  const products = productsQuery.data ?? []
  const uniqueBrands = new Set(products.map((p) => p.brand).filter(Boolean)).size
  const uniqueCategories = new Set(products.map((p) => p.category).filter(Boolean)).size
  const comparisons = Array.isArray(comparisonQuery.data?.comparisons)
    ? comparisonQuery.data.comparisons
    : []

  const toggleCompare = (id: string) => {
    setCompareIds((prev) =>
      prev.includes(id)
        ? prev.filter((item) => item !== id)
        : prev.length < 4
          ? [...prev, id]
          : prev,
    )
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label="Collected Products"
          value={products.length > 0 ? products.length : '—'}
          hint={products.length > 0 ? 'Normalized catalog records' : 'No catalog snapshots collected'}
          icon={Package}
        />
        <StatCard
          label="Observed Brands"
          value={uniqueBrands > 0 ? uniqueBrands : '—'}
          hint={uniqueBrands > 0 ? 'Distinct brand attributions' : 'Awaiting product collection'}
          icon={Tag}
        />
        <StatCard
          label="Categories"
          value={uniqueCategories > 0 ? uniqueCategories : '—'}
          hint={uniqueCategories > 0 ? 'Distinct categories observed' : 'No category records available'}
          icon={Boxes}
        />
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative w-full sm:max-w-xs">
          <Search
            className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500"
            aria-hidden="true"
          />
          <Input
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Filter by product title or brand..."
            aria-label="Filter products"
            className="pl-9"
          />
        </div>
        <Select value={selectedProjectId} onValueChange={setSelectedProjectId}>
          <SelectTrigger className="w-full sm:w-56" aria-label="Filter by research project">
            <SelectValue placeholder="All projects" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Research Projects</SelectItem>
            {projects.map((project) => (
              <SelectItem key={project.id} value={project.id}>
                {project.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={selectedMarketId} onValueChange={setSelectedMarketId}>
          <SelectTrigger className="w-full sm:w-48" aria-label="Filter by market">
            <SelectValue placeholder="All markets" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Markets</SelectItem>
            {markets.map((market) => (
              <SelectItem key={market.id} value={market.id}>
                {market.code} — {market.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {compareIds.length > 0 && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setCompareIds([])}
          >
            Clear Compare ({compareIds.length}/4)
          </Button>
        )}
      </div>

      <Card>
        <CardContent className="p-0">
          {products.length === 0 ? (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Product / Identifier</TableHead>
                    <TableHead>Brand</TableHead>
                    <TableHead>Market</TableHead>
                    <TableHead>Latest Price</TableHead>
                    <TableHead>Quality</TableHead>
                    <TableHead>Collected At</TableHead>
                  </TableRow>
                </TableHeader>
              </Table>
              <div className="p-5">
                <EmptyState
                  icon={Package}
                  badge="Awaiting Collection"
                  title="Product intelligence has not been collected yet"
                  description="Initiate a collection job in the Research Workspace to extract normalized product metadata, specifications, and source attribution."
                  action={
                    <Button asChild variant="secondary" size="sm">
                      <Link to="/research">Open Research Workspace</Link>
                    </Button>
                  }
                />
              </div>
            </>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Compare</TableHead>
                  <TableHead>Product</TableHead>
                  <TableHead>Brand</TableHead>
                  <TableHead>Market</TableHead>
                  <TableHead>Latest Price</TableHead>
                  <TableHead>Quality</TableHead>
                  <TableHead>Collected</TableHead>
                  <TableHead className="text-right">Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {products.map((product) => {
                  const selectedForCompare = compareIds.includes(product.id)
                  return (
                    <TableRow key={product.id}>
                      <TableCell>
                        <input
                          type="checkbox"
                          aria-label={`Compare ${product.title}`}
                          checked={selectedForCompare}
                          onChange={() => toggleCompare(product.id)}
                          className="h-4 w-4 rounded border-border bg-[#0d1524] accent-blue-500"
                        />
                      </TableCell>
                      <TableCell>
                        <div className="space-y-0.5">
                          <p className="font-medium text-slate-100">{product.title}</p>
                          <p className="font-mono text-[11px] text-slate-400">
                            {product.gtin || product.sku || product.external_id}
                            {product.source_key ? ` · ${product.source_key}` : ''}
                          </p>
                        </div>
                      </TableCell>
                      <TableCell className="text-slate-300">{product.brand || '—'}</TableCell>
                      <TableCell className="font-mono text-xs text-slate-300">
                        {product.market_code || '—'}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-200 tabular-nums">
                        {product.latest_price
                          ? `${Number(product.latest_price.price_amount).toFixed(2)} ${product.latest_price.currency_code}`
                          : '—'}
                      </TableCell>
                      <TableCell>
                        <DataQualityBadge status={product.data_quality_status} />
                      </TableCell>
                      <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                        {formatTimestamp(product.collected_at)}
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => setSelectedProductId(product.id)}
                        >
                          Inspect
                        </Button>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {comparisons.length > 0 && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <GitCompare className="h-4 w-4 text-blue-400" aria-hidden="true" />
              <CardTitle>Side-by-Side Product Feature Comparison</CardTitle>
            </div>
            <CardDescription>
              Aligned over{' '}
              {comparisons[0].comparison_basis === 'explicit_selection'
                ? 'selected products'
                : 'validated GTIN/SKU product matches'}{' '}
              — missing specifications are flagged explicitly without guessing
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-6">
            {comparisons.map((group) => (
              <div key={group.comparison_key} className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-slate-100">{group.title}</p>
                  <Badge variant="muted">{group.comparison_basis}</Badge>
                </div>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Attribute</TableHead>
                      <TableHead>Status</TableHead>
                      {group.products.map((gp) => (
                        <TableHead key={gp.product_id}>
                          <div>
                            <p className="text-slate-100">{gp.title}</p>
                            <p className="font-mono text-[10px] text-slate-400">
                              {gp.competitor_name || gp.brand || '—'} ·{' '}
                              {gp.latest_price
                                ? `${Number(gp.latest_price.price_amount).toFixed(2)} ${gp.latest_price.currency_code}`
                                : 'No price'}
                            </p>
                          </div>
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {group.attribute_rows.map((row) => (
                      <TableRow key={row.attribute_key}>
                        <TableCell className="font-medium text-slate-200">{row.label}</TableCell>
                        <TableCell>
                          <Badge
                            variant={
                              row.status === 'shared'
                                ? 'success'
                                : row.status === 'differs'
                                  ? 'default'
                                  : 'warning'
                            }
                          >
                            {row.status}
                          </Badge>
                        </TableCell>
                        {group.products.map((gp) => {
                          const rawVal = row.values_by_product[gp.product_id]
                          const isMissing = rawVal === 'missing' || rawVal === null || rawVal === undefined
                          return (
                            <TableCell
                              key={`${row.attribute_key}-${gp.product_id}`}
                              className={`text-xs ${isMissing ? 'font-mono text-amber-300' : 'text-slate-300'}`}
                            >
                              {Array.isArray(rawVal) ? rawVal.join(', ') : String(rawVal)}
                            </TableCell>
                          )
                        })}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <Dialog
        open={Boolean(selectedProductId)}
        onOpenChange={(open) => !open && setSelectedProductId(null)}
      >
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Product Intelligence Record</DialogTitle>
            <DialogDescription>
              Extracted attributes, source attribution, and available specifications
            </DialogDescription>
          </DialogHeader>
          {productDetailQuery.isLoading ? (
            <LoadingState label="Loading product metadata..." />
          ) : productDetailQuery.data ? (
            <div className="max-h-[70vh] space-y-4 overflow-y-auto pr-1 text-xs">
              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-base font-semibold text-slate-100">
                    {productDetailQuery.data.title}
                  </h3>
                  <DataQualityBadge status={productDetailQuery.data.data_quality_status} />
                </div>
                <p className="text-slate-400">
                  {productDetailQuery.data.brand || 'Unknown brand'}
                  {productDetailQuery.data.category ? ` · ${productDetailQuery.data.category}` : ''}
                </p>
              </div>

              <div className="grid grid-cols-2 gap-3 rounded-md border border-border bg-[#0d1524] p-3">
                <div>
                  <span className="text-slate-400">Source: </span>
                  <span className="font-mono text-blue-300">
                    {productDetailQuery.data.source_key}
                  </span>
                </div>
                <div>
                  <span className="text-slate-400">Collected: </span>
                  <span className="font-mono text-slate-200">
                    {formatTimestamp(productDetailQuery.data.collected_at)}
                  </span>
                </div>
                <div>
                  <span className="text-slate-400">GTIN / Barcode: </span>
                  <span className="font-mono text-slate-200">
                    {productDetailQuery.data.gtin || '—'}
                  </span>
                </div>
                <div>
                  <span className="text-slate-400">SKU / Model: </span>
                  <span className="font-mono text-slate-200">
                    {productDetailQuery.data.sku || productDetailQuery.data.model_number || '—'}
                  </span>
                </div>
              </div>

              {productDetailQuery.data.description && (
                <p className="text-slate-300 leading-relaxed">
                  {productDetailQuery.data.description}
                </p>
              )}

              <div>
                <p className="mb-1.5 font-semibold text-slate-200">Specifications</p>
                {Object.keys(productDetailQuery.data.specifications).length === 0 ? (
                  <p className="text-slate-400">No structured specifications provided by source.</p>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    {Object.entries(productDetailQuery.data.specifications).map(([k, v]) => (
                      <div
                        key={k}
                        className="flex items-center justify-between rounded border border-border bg-[#0d1524] px-2.5 py-1.5"
                      >
                        <span className="text-slate-400">{k}</span>
                        <Badge variant="muted">{String(v)}</Badge>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex items-center justify-between rounded-md border border-border bg-[#0d1524] px-3 py-2">
                <span className="truncate font-mono text-[11px] text-slate-400">
                  {productDetailQuery.data.source_url}
                </span>
                <a
                  href={productDetailQuery.data.product_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex shrink-0 items-center gap-1 font-medium text-blue-400 hover:text-blue-300"
                >
                  Open Source
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
              </div>
            </div>
          ) : null}
        </DialogContent>
      </Dialog>
    </div>
  )
}
