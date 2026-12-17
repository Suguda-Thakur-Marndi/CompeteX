import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthContextValue } from '@/hooks/authContext'
import { SimulationsPage } from '@/pages/SimulationsPage'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const AUTH_VALUE: AuthContextValue = {
  user: {
    id: 'user-1',
    email: 'strategist@competex.ai',
    full_name: 'Maya Chen',
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
  organizations: [
    {
      id: 'org-1',
      name: 'Apex Commerce',
      slug: 'apex-commerce',
      owner_id: 'user-1',
      role: 'owner',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    },
  ],
  activeOrganization: {
    id: 'org-1',
    name: 'Apex Commerce',
    slug: 'apex-commerce',
    owner_id: 'user-1',
    role: 'owner',
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
  activeOrganizationId: 'org-1',
  isAuthenticated: true,
  isLoading: false,
  setActiveOrganizationId: vi.fn(),
  login: vi.fn(),
  register: vi.fn(),
  logout: vi.fn(),
  refreshSession: vi.fn(),
}

function renderSimulations() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={AUTH_VALUE}>
        <MemoryRouter>
          <SimulationsPage />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

describe('Phase 7 Strategy Simulation Observatory UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders empty states cleanly and surfaces error retry state on API failure', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/simulations/scenarios')) {
        return jsonResponse({ detail: 'Simulated API unavailable' }, 503)
      }
      return jsonResponse([])
    })
    vi.stubGlobal('fetch', fetchMock)

    renderSimulations()
    await waitFor(() => {
      expect(screen.getByText('Unable to load strategy simulations')).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('creates and executes a scenario, renders results, sensitivity sweep, comparison, and history', async () => {
    const runPayload = {
      id: 'run-11111111-1111-1111-1111-111111111111',
      organization_id: 'org-1',
      scenario_id: 'sc-1',
      scenario_name: 'Q1 Desk Cut',
      scenario_type: 'pricing_adjustment',
      created_by: 'user-1',
      calculation_version: 'sim-v1.0.0',
      status: 'completed',
      baseline_snapshot: {
        product_id: 'prod-1',
        product_title: 'Desk Stand',
        competitor_id: null,
        competitor_name: 'Apex Peer',
        market_id: 'mkt-1',
        market_country_code: 'US',
        market_currency_code: 'USD',
        observed_price: '50.00',
        observed_currency: 'USD',
        observed_price_target_currency: '46.00',
        target_currency: 'EUR',
        observed_at: '2026-12-17T06:00:00Z',
        data_freshness: 'fresh',
        validated_peer_count: 1,
        peer_min_price: '42.00',
        peer_median_price: '42.00',
        peer_max_price: '42.00',
        peer_currency: 'EUR',
        peer_products: [],
        observed_features: {},
        recent_changes_count: 0,
        match_confidence: null,
        is_validated_match: false,
        missing_fields: [],
        limitations: ['Peer cohort relies on category grouping.'],
        evidence_refs: [],
      },
      assumptions_snapshot: [
        {
          assumption_key: 'proposed_price',
          assumption_value: '40.00',
          numeric_value: '40.00',
          unit: 'currency',
          currency: 'EUR',
          source_type: 'user_input',
          source_reference: 'scenario.config_payload.proposed_price',
        },
      ],
      results: [
        {
          id: 'res-1',
          metric_key: 'proposed_price',
          metric_label: 'Unit Price Impact',
          category: 'pricing',
          baseline_value: '46.00',
          simulated_value: '40.00',
          difference_value: '-6.00',
          percentage_difference: '-13.0435',
          display_value: null,
          value_status: 'calculated',
          unit: 'currency',
          currency: 'EUR',
          formula_id: 'price_diff_v1',
          rounding_policy: 'ROUND_HALF_UP_2DP_ISO4217',
          methodology: 'proposed_price - baseline_price in Decimal.',
          confidence: 0.72,
          evidence_metadata: {},
          calculated_at: '2026-12-17T06:00:00Z',
        },
        {
          id: 'res-2',
          metric_key: 'unit_gross_margin',
          metric_label: 'Unit Gross Margin',
          category: 'margin',
          baseline_value: null,
          simulated_value: null,
          difference_value: null,
          percentage_difference: null,
          display_value: 'Unavailable (unit cost not supplied)',
          value_status: 'unavailable',
          unit: 'currency',
          currency: 'EUR',
          formula_id: 'unit_margin_v1',
          rounding_policy: 'ROUND_HALF_UP_2DP_ISO4217',
          methodology: 'Gross margin requires user-supplied unit_cost.',
          confidence: 0.72,
          evidence_metadata: {},
          calculated_at: '2026-12-17T06:00:00Z',
        },
      ],
      fx_provenance: [
        {
          original_amount: '50.00',
          original_currency: 'USD',
          target_currency: 'EUR',
          converted_amount: '46.00',
          exchange_rate: '0.92000000',
          observation_date: '2026-12-17',
          rate_timestamp: '2026-12-17T16:00:00Z',
          fx_source: 'Frankfurter API v2 (Blended)',
          rate_type: 'blended',
          provider_key: 'blended',
          api_version: 'v2',
          conversion_status: 'converted',
          fallback_applied: false,
          fallback_policy: 'strict',
          fallback_reason: null,
          unavailable_reason: null,
          label: 'Baseline price (Desk Stand)',
        },
      ],
      confidence_score: 0.72,
      confidence_tier: 'medium',
      confidence_breakdown: null,
      warnings: ['Unverified product equivalence'],
      evidence_metadata: {},
      ai_interpretation: {
        summary: 'Conditional cut positions Unit Price at 40.00 EUR (-13.0435%).',
        key_drivers: ['Assumption: proposed_price = 40.00 EUR'],
        tradeoffs: ['Gross margin unavailable without unit cost.'],
        evidence_gaps: ['Unverified product equivalence'],
        ai_used: false,
        ai_provider: null,
        ai_model: null,
        fallback_note: 'Model credentials unconfigured; returned deterministic explanation.',
        disclaimer: 'Conditional scenario estimate; never guaranteed sales.',
      },
      started_at: '2026-12-17T06:00:00Z',
      completed_at: '2026-12-17T06:00:01Z',
      error_details: null,
      created_at: '2026-12-17T06:00:00Z',
    }

    const runsList = [runPayload]
    const scenariosList = [
      {
        id: 'sc-1',
        organization_id: 'org-1',
        created_by: 'user-1',
        name: 'Q1 Desk Cut',
        description: null,
        scenario_type: 'pricing_adjustment',
        market_id: 'mkt-1',
        product_id: 'prod-1',
        target_currency: 'EUR',
        status: 'active',
        config_payload: { pricing_mode: 'manual', proposed_price: '40.00' },
        assumptions: runPayload.assumptions_snapshot,
        latest_run_id: runPayload.id,
        latest_run_status: 'completed',
        created_at: '2026-12-17T06:00:00Z',
        updated_at: '2026-12-17T06:00:01Z',
      },
    ]

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/simulations/scenarios') && init?.method === 'POST') {
        return jsonResponse(scenariosList[0], 201)
      }
      if (url.includes('/simulations/scenarios/sc-1/run') && init?.method === 'POST') {
        return jsonResponse(runPayload, 201)
      }
      if (url.includes('/sensitivity') && init?.method === 'POST') {
        return jsonResponse({
          simulation_run_id: runPayload.id,
          scenario_id: 'sc-1',
          target_metric_key: 'proposed_price',
          currency: 'EUR',
          methodology: 'One-at-a-time Decimal sweep.',
          disclaimer: 'Mathematical sensitivity sweep only.',
          points: [
            {
              parameter_key: 'price_change_pct',
              parameter_value: '-20.0000',
              metric_key: 'proposed_price',
              baseline_value: '46.00',
              simulated_value: '36.80',
              delta_value: '-9.20',
              pct_delta: '-20.0000',
              currency: 'EUR',
              unit: 'currency',
              value_status: 'calculated',
            },
            {
              parameter_key: 'price_change_pct',
              parameter_value: '0.0000',
              metric_key: 'proposed_price',
              baseline_value: '46.00',
              simulated_value: '46.00',
              delta_value: '0.00',
              pct_delta: '0.0000',
              currency: 'EUR',
              unit: 'currency',
              value_status: 'calculated',
            },
          ],
          ranked_drivers: [
            {
              parameter_key: 'price_change_pct',
              min_outcome: '36.80',
              max_outcome: '46.00',
              impact_span: '9.2000',
              unit: 'currency',
              currency: 'EUR',
            },
          ],
          limitations: [],
        })
      }
      if (url.includes('/simulations/scenarios')) {
        return jsonResponse({ organization_id: 'org-1', total_count: 1, scenarios: scenariosList })
      }
      if (url.includes('/simulations/runs')) {
        return jsonResponse({ organization_id: 'org-1', total_count: 1, runs: runsList })
      }
      if (url.includes('/simulations/comparisons')) {
        return jsonResponse({ organization_id: 'org-1', total_count: 0, comparisons: [] })
      }
      if (url.includes('/products')) {
        return jsonResponse([
          {
            id: 'prod-1',
            organization_id: 'org-1',
            title: 'Desk Stand',
            latest_price: { price_amount: '50.00', currency_code: 'USD' },
          },
        ])
      }
      if (url.includes('/markets')) {
        return jsonResponse([
          { id: 'mkt-1', code: 'US', name: 'United States', country_code: 'US', currency_code: 'USD' },
        ])
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    const user = userEvent.setup()
    renderSimulations()

    await waitFor(() => {
      expect(screen.getByText('What-If Scenario Builder')).toBeInTheDocument()
    })

    // Client validation guard before filling fields
    await user.click(screen.getByRole('button', { name: 'Save & Run Simulation' }))
    expect(screen.getByText('Scenario name must be at least 2 characters.')).toBeInTheDocument()

    await user.type(screen.getByLabelText('Scenario Name'), 'Q1 Desk Cut')
    await user.type(screen.getByLabelText('Proposed Price (Optional)'), '40.00')
    await user.click(screen.getByRole('button', { name: 'Save & Run Simulation' }))

    await waitFor(() => {
      expect(screen.getByText('Deterministic Calculation Metrics')).toBeInTheDocument()
    })
    expect(screen.getByText('Unit Price Impact')).toBeInTheDocument()
    expect(screen.getByText('Unavailable (unit cost not supplied)')).toBeInTheDocument()
    expect(screen.getAllByText('Unverified product equivalence').length).toBeGreaterThanOrEqual(1)

    // FX Provenance toggle works
    const fxBtn = screen.getByRole('button', { name: /FX: Frankfurter API v2/i })
    await user.click(fxBtn)
    expect(screen.getByText('Exchange Rate Date')).toBeInTheDocument()

    // Trigger sensitivity sweep
    await user.click(screen.getByRole('button', { name: 'Run Sweep' }))
    await waitFor(() => {
      expect(screen.getByText(/Span: 9\.2000 EUR/i)).toBeInTheDocument()
    })

    // Switch to History & Comparisons tabs
    await user.click(screen.getByRole('tab', { name: /History/i }))
    expect(screen.getByText('Saved Scenarios (1)')).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: /Comparisons/i }))
    expect(screen.getByText('Need at least 2 completed simulation runs')).toBeInTheDocument()
  })

  it('compares two completed simulation runs and inspects historical results', async () => {
    const baseRun = {
      organization_id: 'org-1',
      scenario_id: 'sc-1',
      created_by: 'user-1',
      calculation_version: 'sim-v1.0.0',
      status: 'completed',
      baseline_snapshot: {
        product_id: 'prod-1',
        product_title: 'Desk Stand',
        competitor_id: null,
        competitor_name: null,
        market_id: 'mkt-1',
        market_country_code: 'US',
        market_currency_code: 'USD',
        observed_price: '50.00',
        observed_currency: 'USD',
        observed_price_target_currency: '50.00',
        target_currency: 'USD',
        observed_at: '2026-12-17T06:00:00Z',
        data_freshness: 'fresh',
        validated_peer_count: 1,
        peer_min_price: '45.00',
        peer_median_price: '45.00',
        peer_max_price: '45.00',
        peer_currency: 'USD',
        peer_products: [],
        observed_features: {},
        recent_changes_count: 0,
        match_confidence: null,
        is_validated_match: false,
        missing_fields: [],
        limitations: [],
        evidence_refs: [],
      },
      assumptions_snapshot: [],
      results: [],
      fx_provenance: [],
      confidence_score: 0.78,
      confidence_tier: 'medium',
      confidence_breakdown: null,
      warnings: [],
      evidence_metadata: {},
      ai_interpretation: null,
      started_at: '2026-12-17T06:00:00Z',
      completed_at: '2026-12-17T06:00:01Z',
      error_details: null,
      created_at: '2026-12-17T06:00:00Z',
    }
    const runs = [
      { ...baseRun, id: 'run-a', scenario_name: 'Price Cut 44', scenario_type: 'pricing_adjustment' },
      { ...baseRun, id: 'run-b', scenario_name: '15% Holiday Off', scenario_type: 'discount_campaign' },
    ]
    const createdComparison = {
      id: 'cmp-1',
      organization_id: 'org-1',
      name: 'Price vs Promo',
      description: null,
      created_by: 'user-1',
      target_currency: 'USD',
      rows: [
        {
          simulation_run_id: 'run-a',
          scenario_id: 'sc-1',
          scenario_name: 'Price Cut 44',
          scenario_type: 'pricing_adjustment',
          display_order: 0,
          market_country_code: 'US',
          currency: 'USD',
          baseline_price: '50.00',
          simulated_primary_value: '44.00',
          primary_metric_key: 'proposed_price',
          primary_delta: '-6.00',
          primary_pct_delta: '-12.0000',
          confidence_score: 0.78,
          confidence_tier: 'medium',
          assumptions_count: 1,
          key_assumptions: ['proposed_price=44.00 USD'],
          warnings: [],
        },
        {
          simulation_run_id: 'run-b',
          scenario_id: 'sc-2',
          scenario_name: '15% Holiday Off',
          scenario_type: 'discount_campaign',
          display_order: 1,
          market_country_code: 'US',
          currency: 'USD',
          baseline_price: '50.00',
          simulated_primary_value: '42.50',
          primary_metric_key: 'promotional_price',
          primary_delta: '-7.50',
          primary_pct_delta: '-15.0000',
          confidence_score: 0.78,
          confidence_tier: 'medium',
          assumptions_count: 1,
          key_assumptions: ['discount_percentage=15'],
          warnings: [],
        },
      ],
      metric_matrix: [],
      comparability_warnings: [],
      methodology: 'Compares persisted SimulationRuns.',
      created_at: '2026-12-17T06:05:00Z',
    }
    let cmpList = [] as Array<typeof createdComparison>

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url.includes('/simulations/comparisons') && init?.method === 'POST') {
          cmpList = [createdComparison]
          return jsonResponse(createdComparison, 201)
        }
        if (url.includes('/simulations/comparisons')) {
          return jsonResponse({ organization_id: 'org-1', total_count: cmpList.length, comparisons: cmpList })
        }
        if (url.includes('/simulations/runs')) {
          return jsonResponse({ organization_id: 'org-1', total_count: runs.length, runs })
        }
        if (url.includes('/simulations/scenarios')) {
          return jsonResponse({ organization_id: 'org-1', total_count: 0, scenarios: [] })
        }
        return jsonResponse([])
      }),
    )

    const user = userEvent.setup()
    renderSimulations()

    await waitFor(() => {
      expect(screen.getByRole('tab', { name: /Comparisons/i })).toBeInTheDocument()
    })

    await user.click(screen.getByRole('tab', { name: /Comparisons/i }))
    await user.type(screen.getByLabelText('Comparison Title'), 'Price vs Promo')
    await user.click(screen.getByLabelText('Select run Price Cut 44'))
    await user.click(screen.getByLabelText('Select run 15% Holiday Off'))
    await user.click(screen.getByRole('button', { name: /Create Comparison \(2 selected\)/i }))

    await waitFor(() => {
      expect(screen.getByText('Price vs Promo')).toBeInTheDocument()
    })
    expect(screen.getByText('44.00')).toBeInTheDocument()
    expect(screen.getByText('42.50')).toBeInTheDocument()
  })
})
