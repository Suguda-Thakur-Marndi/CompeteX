import { useState, type FormEvent } from 'react'
import { AlertTriangle, Play, Plus, Trash2 } from 'lucide-react'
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
import type { Product } from '@/types/collection'
import type { Market } from '@/types/market'
import type { AssumptionSourceType, SimulationScenarioType } from '@/types/simulation'

const SCENARIO_LABELS: Record<SimulationScenarioType, { label: string; summary: string }> = {
  pricing_adjustment: {
    label: 'Pricing Adjustment',
    summary: 'Model price changes, peer matching, or spread targets using observed listings.',
  },
  discount_campaign: {
    label: 'Discount Campaign',
    summary: 'Calculate exact promotional price & concession without claiming demand lift.',
  },
  competitor_price_change: {
    label: 'Competitor Price Change',
    summary: 'Simulate hypothetical competitor price or stock shifts against your reference price.',
  },
  product_feature_change: {
    label: 'Product Feature Change',
    summary: 'Evaluate feature coverage and parity closure without fabricating sales impact.',
  },
  market_entry: {
    label: 'Market Entry',
    summary: 'Explore currency-normalized entry pricing and landed costs against target peers.',
  },
  positioning_change: {
    label: 'Positioning Change',
    summary: 'Assess alignment with budget, mid-range, or premium observed cohort bands.',
  },
  custom_scenario: {
    label: 'Custom Scenario (Allow-Listed)',
    summary: 'Compose registered safe Decimal operations with zero arbitrary code execution.',
  },
}

interface CustomAssumptionDraft {
  assumption_key: string
  assumption_value: string
  unit: string
  currency: string
}

interface ScenarioBuilderPanelProps {
  organizationId?: string
  products: Product[]
  markets: Market[]
  isSubmitting: boolean
  errorMessage: string | null
  onSubmit: (input: {
    organizationId: string
    name: string
    description?: string
    scenarioType: SimulationScenarioType
    marketId?: string
    productId?: string
    targetCurrency?: string
    fxFallbackPolicy: 'strict' | 'prior_available'
    effectiveDate?: string
    configPayload: Record<string, unknown>
    assumptions: Array<{
      assumption_key: string
      assumption_value: string
      unit?: string
      currency?: string
      source_type?: AssumptionSourceType
    }>
  }) => Promise<void>
}

export function ScenarioBuilderPanel({
  organizationId,
  products,
  markets,
  isSubmitting,
  errorMessage,
  onSubmit,
}: ScenarioBuilderPanelProps) {
  const [scenarioType, setScenarioType] = useState<SimulationScenarioType>('pricing_adjustment')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [productId, setProductId] = useState<string>('none')
  const [marketId, setMarketId] = useState<string>('none')
  const [targetCurrency, setTargetCurrency] = useState<string>('native')
  const [fxPolicy, setFxPolicy] = useState<'strict' | 'prior_available'>('strict')
  const [effectiveDate, setEffectiveDate] = useState('')

  // Scenario-type fields
  const [pricingMode, setPricingMode] = useState('manual')
  const [proposedPrice, setProposedPrice] = useState('')
  const [adjustmentPercent, setAdjustmentPercent] = useState('')
  const [unitCost, setUnitCost] = useState('')

  const [discountMode, setDiscountMode] = useState<'percentage' | 'amount'>('percentage')
  const [discountValue, setDiscountValue] = useState('')
  const [campaignDays, setCampaignDays] = useState('14')

  const [competitorChangeType, setCompetitorChangeType] = useState('price_reduction')
  const [competitorPriceInput, setCompetitorPriceInput] = useState('')

  const [featureAdditions, setFeatureAdditions] = useState('')
  const [featureRemovals, setFeatureRemovals] = useState('')

  const [targetCountryCode, setTargetCountryCode] = useState('DE')
  const [shippingCost, setShippingCost] = useState('')

  const [positioningTier, setPositioningTier] = useState('mid_range')
  const [customOpKey, setCustomOpKey] = useState('price_delta')

  const [customAssumptions, setCustomAssumptions] = useState<CustomAssumptionDraft[]>([])
  const [localValidationError, setLocalValidationError] = useState<string | null>(null)

  const selectedProduct = products.find((p) => p.id === productId)
  const selectedMarket = markets.find((m) => m.id === marketId)

  const addAssumptionRow = () => {
    setCustomAssumptions((prev) => [
      ...prev,
      { assumption_key: '', assumption_value: '', unit: 'currency', currency: '' },
    ])
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setLocalValidationError(null)
    if (!organizationId) {
      setLocalValidationError('Select an active organization workspace first.')
      return
    }
    if (name.trim().length < 2) {
      setLocalValidationError('Scenario name must be at least 2 characters.')
      return
    }

    const config: Record<string, unknown> = {}
    if (effectiveDate.trim()) {
      config.effective_date = effectiveDate.trim()
    }
    if (unitCost.trim()) {
      config.unit_cost = unitCost.trim()
    }

    if (scenarioType === 'pricing_adjustment') {
      config.pricing_mode = pricingMode
      if (proposedPrice.trim()) config.proposed_price = proposedPrice.trim()
      if (adjustmentPercent.trim()) config.adjustment_percent = adjustmentPercent.trim()
      if (pricingMode === 'manual' && !proposedPrice.trim() && !adjustmentPercent.trim()) {
        setLocalValidationError(
          'Enter a proposed price or percentage adjustment for manual pricing simulation.',
        )
        return
      }
    } else if (scenarioType === 'discount_campaign') {
      if (!discountValue.trim()) {
        setLocalValidationError('Enter a discount percentage or fixed monetary discount.')
        return
      }
      if (discountMode === 'percentage') {
        config.discount_percentage = discountValue.trim()
      } else {
        config.discount_amount = discountValue.trim()
      }
      config.campaign_duration_days = Number(campaignDays) || 14
    } else if (scenarioType === 'competitor_price_change') {
      config.competitor_change_type = competitorChangeType
      if (competitorChangeType !== 'availability_change') {
        if (!competitorPriceInput.trim()) {
          setLocalValidationError('Enter the hypothetical competitor price or delta percentage.')
          return
        }
        if (competitorChangeType === 'discount_introduced') {
          config.competitor_discount_percent = competitorPriceInput.trim()
        } else {
          config.competitor_proposed_price = competitorPriceInput.trim()
        }
      } else {
        config.competitor_availability = 'out_of_stock'
      }
    } else if (scenarioType === 'product_feature_change') {
      const adds = featureAdditions
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
      const rems = featureRemovals
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
      if (!adds.length && !rems.length) {
        setLocalValidationError('Specify at least one feature addition or removal.')
        return
      }
      config.feature_additions = adds
      config.feature_removals = rems
    } else if (scenarioType === 'market_entry') {
      config.target_country_code = (
        selectedMarket?.country_code ||
        targetCountryCode ||
        'US'
      ).toUpperCase()
      if (proposedPrice.trim()) config.proposed_price = proposedPrice.trim()
      if (shippingCost.trim()) config.shipping_cost = shippingCost.trim()
      if (!proposedPrice.trim()) {
        setLocalValidationError('Enter a proposed market entry price.')
        return
      }
    } else if (scenarioType === 'positioning_change') {
      config.positioning_tier = positioningTier
      if (proposedPrice.trim()) config.proposed_price = proposedPrice.trim()
    } else if (scenarioType === 'custom_scenario') {
      config.operations = [
        {
          operation_key: customOpKey,
          label: `Custom: ${customOpKey}`,
          inputs: {
            ...(proposedPrice.trim() ? { proposed_price: proposedPrice.trim() } : {}),
            ...(adjustmentPercent.trim() ? { percentage: adjustmentPercent.trim() } : {}),
            ...(unitCost.trim() ? { unit_cost: unitCost.trim() } : {}),
            ...(shippingCost.trim() ? { shipping_cost: shippingCost.trim() } : {}),
          },
        },
      ]
    }

    const extraAssumptions = customAssumptions
      .filter((a) => a.assumption_key.trim() && a.assumption_value.trim())
      .map((a) => ({
        assumption_key: a.assumption_key.trim(),
        assumption_value: a.assumption_value.trim(),
        unit: a.unit.trim() || undefined,
        currency: a.currency.trim() ? a.currency.trim().toUpperCase() : undefined,
        source_type: 'user_input' as const,
      }))

    await onSubmit({
      organizationId,
      name: name.trim(),
      description: description.trim() || undefined,
      scenarioType,
      marketId: marketId === 'none' ? undefined : marketId,
      productId: productId === 'none' ? undefined : productId,
      targetCurrency: targetCurrency === 'native' ? undefined : targetCurrency,
      fxFallbackPolicy: fxPolicy,
      effectiveDate: effectiveDate.trim() || undefined,
      configPayload: config,
      assumptions: extraAssumptions,
    })
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">What-If Scenario Builder</CardTitle>
        <CardDescription>
          Construct deterministic simulations grounded strictly in observed baseline listings and
          explicitly attributed user assumptions.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-5">
          {(localValidationError || errorMessage) && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-md border border-red-500/40 bg-red-950/30 p-3 text-xs text-red-200"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" aria-hidden="true" />
              <span>{localValidationError || errorMessage}</span>
            </div>
          )}

          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="sim-name">Scenario Name</Label>
              <Input
                id="sim-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g., Q1 10% Price Reduction vs Peers"
              />
            </div>

            <div className="space-y-1.5">
              <Label>Scenario Category</Label>
              <Select
                value={scenarioType}
                onValueChange={(v) => setScenarioType(v as SimulationScenarioType)}
              >
                <SelectTrigger aria-label="Select scenario category">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.entries(SCENARIO_LABELS).map(([key, meta]) => (
                    <SelectItem key={key} value={key}>
                      {meta.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-[11px] text-slate-400">{SCENARIO_LABELS[scenarioType].summary}</p>
            </div>

            <div className="space-y-1.5">
              <Label>Target Product Baseline (Optional)</Label>
              <Select value={productId} onValueChange={setProductId}>
                <SelectTrigger aria-label="Select product baseline">
                  <SelectValue placeholder="Workspace product scope" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">No specific product (user baseline)</SelectItem>
                  {products.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.title.slice(0, 48)}
                      {p.latest_price
                        ? ` (${p.latest_price.price_amount} ${p.latest_price.currency_code})`
                        : ''}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>Target Market</Label>
              <Select value={marketId} onValueChange={setMarketId}>
                <SelectTrigger aria-label="Select target market">
                  <SelectValue placeholder="All / default market" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">Product / Default Market</SelectItem>
                  {markets.map((m) => (
                    <SelectItem key={m.id} value={m.id}>
                      {m.country_code} · {m.name} ({m.currency_code})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>Currency Normalization (Frankfurter v2)</Label>
              <Select value={targetCurrency} onValueChange={setTargetCurrency}>
                <SelectTrigger aria-label="Select simulation currency">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="native">Native Observed Currency</SelectItem>
                  <SelectItem value="USD">USD (FX Normalized)</SelectItem>
                  <SelectItem value="EUR">EUR (FX Normalized)</SelectItem>
                  <SelectItem value="GBP">GBP (FX Normalized)</SelectItem>
                  <SelectItem value="INR">INR (FX Normalized)</SelectItem>
                  <SelectItem value="JPY">JPY (FX Normalized)</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>Historical FX Policy & Effective Date</Label>
              <div className="flex gap-2">
                <Select
                  value={fxPolicy}
                  onValueChange={(v) => setFxPolicy(v as 'strict' | 'prior_available')}
                >
                  <SelectTrigger aria-label="Select FX fallback policy" className="w-[140px]">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="strict">Strict Date</SelectItem>
                    <SelectItem value="prior_available">Prior Date</SelectItem>
                  </SelectContent>
                </Select>
                <Input
                  type="date"
                  aria-label="Simulation effective date"
                  value={effectiveDate}
                  onChange={(e) => setEffectiveDate(e.target.value)}
                />
              </div>
            </div>
          </div>

          {selectedProduct && (
            <div className="flex flex-wrap items-center gap-2 rounded-md border border-slate-700/70 bg-[#0b1322] px-3 py-2 text-xs text-slate-300">
              <Badge variant="success">Observed Baseline</Badge>
              <span className="font-medium text-slate-100">{selectedProduct.title}</span>
              <span className="font-mono text-blue-300">
                {selectedProduct.latest_price
                  ? `${selectedProduct.latest_price.price_amount} ${selectedProduct.latest_price.currency_code}`
                  : 'No price observation recorded'}
              </span>
              {selectedProduct.competitor_name && (
                <span className="text-slate-400">· Vendor: {selectedProduct.competitor_name}</span>
              )}
            </div>
          )}

          {/* Category-Specific Inputs */}
          <div className="grid gap-4 rounded-md border border-border bg-[#0b1220] p-4 md:grid-cols-3">
            {scenarioType === 'pricing_adjustment' && (
              <>
                <div className="space-y-1.5">
                  <Label>Pricing Strategy Mode</Label>
                  <Select value={pricingMode} onValueChange={setPricingMode}>
                    <SelectTrigger aria-label="Select pricing adjustment mode">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="manual">Manual Proposed Price / %</SelectItem>
                      <SelectItem value="match_peer_median">Match Competitor Median</SelectItem>
                      <SelectItem value="below_peer_median">Position Below Median</SelectItem>
                      <SelectItem value="above_peer_median">Position Above Median</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-proposed-price">Proposed Price (Optional)</Label>
                  <Input
                    id="sim-proposed-price"
                    value={proposedPrice}
                    onChange={(e) => setProposedPrice(e.target.value)}
                    placeholder="e.g., 2.50"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-adj-pct">Adjustment % or Unit Cost (Optional)</Label>
                  <div className="flex gap-2">
                    <Input
                      id="sim-adj-pct"
                      value={adjustmentPercent}
                      onChange={(e) => setAdjustmentPercent(e.target.value)}
                      placeholder="% e.g. -10"
                    />
                    <Input
                      aria-label="Supplied unit cost"
                      value={unitCost}
                      onChange={(e) => setUnitCost(e.target.value)}
                      placeholder="Unit cost"
                    />
                  </div>
                </div>
              </>
            )}

            {scenarioType === 'discount_campaign' && (
              <>
                <div className="space-y-1.5">
                  <Label>Discount Type</Label>
                  <Select
                    value={discountMode}
                    onValueChange={(v) => setDiscountMode(v as 'percentage' | 'amount')}
                  >
                    <SelectTrigger aria-label="Select discount mode">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="percentage">Percentage Discount (%)</SelectItem>
                      <SelectItem value="amount">Fixed Monetary Discount</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-disc-val">
                    {discountMode === 'percentage' ? 'Discount Percentage (%)' : 'Discount Amount'}
                  </Label>
                  <Input
                    id="sim-disc-val"
                    value={discountValue}
                    onChange={(e) => setDiscountValue(e.target.value)}
                    placeholder={discountMode === 'percentage' ? '15' : '0.50'}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-camp-days">Campaign Duration (Days)</Label>
                  <Input
                    id="sim-camp-days"
                    value={campaignDays}
                    onChange={(e) => setCampaignDays(e.target.value)}
                    placeholder="14"
                  />
                </div>
              </>
            )}

            {scenarioType === 'competitor_price_change' && (
              <>
                <div className="space-y-1.5">
                  <Label>Competitor Change Type</Label>
                  <Select value={competitorChangeType} onValueChange={setCompetitorChangeType}>
                    <SelectTrigger aria-label="Select competitor change type">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="price_reduction">Price Reduction</SelectItem>
                      <SelectItem value="price_increase">Price Increase</SelectItem>
                      <SelectItem value="discount_introduced">Discount Introduced (%)</SelectItem>
                      <SelectItem value="availability_change">Stock Availability Shift</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5 md:col-span-2">
                  <Label htmlFor="sim-comp-val">
                    {competitorChangeType === 'discount_introduced'
                      ? 'Hypothetical Competitor Discount (%)'
                      : 'Hypothetical Competitor Proposed Price'}
                  </Label>
                  <Input
                    id="sim-comp-val"
                    disabled={competitorChangeType === 'availability_change'}
                    value={competitorPriceInput}
                    onChange={(e) => setCompetitorPriceInput(e.target.value)}
                    placeholder={competitorChangeType === 'availability_change' ? 'Out of Stock' : 'e.g., 2.40'}
                  />
                </div>
              </>
            )}

            {scenarioType === 'product_feature_change' && (
              <>
                <div className="space-y-1.5 md:col-span-2">
                  <Label htmlFor="sim-feat-adds">Features Added (Comma-Separated)</Label>
                  <Input
                    id="sim-feat-adds"
                    value={featureAdditions}
                    onChange={(e) => setFeatureAdditions(e.target.value)}
                    placeholder="e.g., waterproof_coating, extended_warranty"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-feat-rems">Features Removed (Comma-Separated)</Label>
                  <Input
                    id="sim-feat-rems"
                    value={featureRemovals}
                    onChange={(e) => setFeatureRemovals(e.target.value)}
                    placeholder="Optional"
                  />
                </div>
              </>
            )}

            {scenarioType === 'market_entry' && (
              <>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-entry-country">Target Country Code</Label>
                  <Input
                    id="sim-entry-country"
                    value={selectedMarket?.country_code || targetCountryCode}
                    onChange={(e) => setTargetCountryCode(e.target.value.toUpperCase())}
                    placeholder="DE"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-entry-price">Proposed Entry Price</Label>
                  <Input
                    id="sim-entry-price"
                    value={proposedPrice}
                    onChange={(e) => setProposedPrice(e.target.value)}
                    placeholder="e.g., 3.50"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-entry-ship">User Shipping Cost (Optional)</Label>
                  <Input
                    id="sim-entry-ship"
                    value={shippingCost}
                    onChange={(e) => setShippingCost(e.target.value)}
                    placeholder="e.g., 0.80"
                  />
                </div>
              </>
            )}

            {scenarioType === 'positioning_change' && (
              <>
                <div className="space-y-1.5">
                  <Label>Target Positioning Tier</Label>
                  <Select value={positioningTier} onValueChange={setPositioningTier}>
                    <SelectTrigger aria-label="Select positioning tier">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="budget">Budget (Cohort p25)</SelectItem>
                      <SelectItem value="mid_range">Mid-Range (Median)</SelectItem>
                      <SelectItem value="premium">Premium (Cohort p75)</SelectItem>
                      <SelectItem value="feature_led">Feature-Led</SelectItem>
                      <SelectItem value="competitor_matching">Competitor-Matching</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5 md:col-span-2">
                  <Label htmlFor="sim-pos-price">Target Positioning Price (Optional)</Label>
                  <Input
                    id="sim-pos-price"
                    value={proposedPrice}
                    onChange={(e) => setProposedPrice(e.target.value)}
                    placeholder="Uses observed price if omitted"
                  />
                </div>
              </>
            )}

            {scenarioType === 'custom_scenario' && (
              <>
                <div className="space-y-1.5">
                  <Label>Registered Safe Operation</Label>
                  <Select value={customOpKey} onValueChange={setCustomOpKey}>
                    <SelectTrigger aria-label="Select safe custom operation">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="price_delta">price_delta</SelectItem>
                      <SelectItem value="percentage_adjustment">percentage_adjustment</SelectItem>
                      <SelectItem value="cost_margin_delta">cost_margin_delta</SelectItem>
                      <SelectItem value="fx_spread_check">fx_spread_check</SelectItem>
                      <SelectItem value="breakeven_price_floor">breakeven_price_floor</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-custom-price">Proposed Price / Unit Cost</Label>
                  <div className="flex gap-2">
                    <Input
                      id="sim-custom-price"
                      value={proposedPrice}
                      onChange={(e) => setProposedPrice(e.target.value)}
                      placeholder="Price"
                    />
                    <Input
                      aria-label="Custom unit cost"
                      value={unitCost}
                      onChange={(e) => setUnitCost(e.target.value)}
                      placeholder="Unit cost"
                    />
                  </div>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sim-custom-extra">% Adjustment or Shipping</Label>
                  <div className="flex gap-2">
                    <Input
                      id="sim-custom-extra"
                      value={adjustmentPercent}
                      onChange={(e) => setAdjustmentPercent(e.target.value)}
                      placeholder="% delta"
                    />
                    <Input
                      aria-label="Custom shipping cost"
                      value={shippingCost}
                      onChange={(e) => setShippingCost(e.target.value)}
                      placeholder="Shipping"
                    />
                  </div>
                </div>
              </>
            )}
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <Label>Additional User Assumptions (Attributed Explicitly as user_input)</Label>
              <Button type="button" variant="outline" size="sm" onClick={addAssumptionRow}>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Add Assumption
              </Button>
            </div>
            {customAssumptions.map((row, idx) => (
              <div key={idx} className="grid gap-2 sm:grid-cols-4">
                <Input
                  placeholder="Assumption key"
                  value={row.assumption_key}
                  onChange={(e) =>
                    setCustomAssumptions((prev) =>
                      prev.map((x, i) => (i === idx ? { ...x, assumption_key: e.target.value } : x)),
                    )
                  }
                />
                <Input
                  placeholder="Value"
                  value={row.assumption_value}
                  onChange={(e) =>
                    setCustomAssumptions((prev) =>
                      prev.map((x, i) => (i === idx ? { ...x, assumption_value: e.target.value } : x)),
                    )
                  }
                />
                <Input
                  placeholder="Currency / unit"
                  value={row.currency}
                  onChange={(e) =>
                    setCustomAssumptions((prev) =>
                      prev.map((x, i) => (i === idx ? { ...x, currency: e.target.value } : x)),
                    )
                  }
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    setCustomAssumptions((prev) => prev.filter((_, i) => i !== idx))
                  }
                >
                  <Trash2 className="h-3.5 w-3.5 text-red-400" aria-hidden="true" />
                  Remove
                </Button>
              </div>
            ))}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="sim-desc">Strategic Notes (Optional)</Label>
            <Input
              id="sim-desc"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Context for stakeholders or executive comparison..."
            />
          </div>

          <div className="flex items-center justify-end gap-3">
            <Button type="submit" disabled={isSubmitting}>
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {isSubmitting ? 'Running Simulation...' : 'Save & Run Simulation'}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
