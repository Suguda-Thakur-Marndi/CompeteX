import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthContextValue } from '@/hooks/authContext'
import { ExecutiveReportsModule } from '@/modules/strategic/ExecutiveReportsModule'
import { RecommendationsModule } from '@/modules/strategic/RecommendationsModule'
import { StrategicOverviewModule } from '@/modules/strategic/StrategicOverviewModule'
import { ExecutiveReportDetailPage } from '@/pages/ExecutiveReportDetailPage'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const AUTH_VALUE: AuthContextValue = {
  user: {
    id: 'user-1',
    email: 'strategist@competex.test',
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

function renderWithAuth(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={AUTH_VALUE}>
        <MemoryRouter>{ui}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

function buildConfidence(score = 0.84, tier: 'high' | 'medium' | 'low' | 'insufficient' = 'high') {
  return {
    score,
    tier,
    sample_size_factor: score,
    match_factor: score,
    freshness_factor: 1.0,
    source_diversity_factor: 0.8,
    consistency_factor: 1.0,
    limiting_factors: ['Observed catalog sample does not imply total company revenue.'],
  }
}

describe('Phase 6 Strategic Intelligence Observatory UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders competitor unobserved gaps, pricing target omissions, tri-state features, and honest insufficient customer reviews', async () => {
    const mockFetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/markets')) {
        return jsonResponse([])
      }
      if (url.includes('/strategic-intelligence/overview')) {
        return jsonResponse({
          analysis_run_id: 'run-1',
          organization_id: 'org-1',
          country_code: 'US',
          target_currency: 'USD',
          window_days: 30,
          generated_at: '2026-12-16T10:00:00Z',
          executive_summary:
            'Evaluated 1 competitor profile(s) and 1 matched pricing posture across US listings.',
          ai_used: false,
          ai_provider: null,
          ai_model: null,
          overall_confidence: buildConfidence(),
          counts: {
            competitors_analyzed: 1,
            pricing_strategies: 1,
            positioning_matrices: 1,
            market_opportunities: 1,
            recommendations: 1,
            high_or_critical_recommendations: 1,
          },
          top_recommendations: [],
          market_opportunities: [],
          customer_needs_status: 'insufficient_data',
          data_quality: {},
          limitations: ['Customer review needs status: insufficient_data.'],
          methodology: 'Deterministic Phase 6 engine',
        })
      }
      if (url.includes('/strategic-intelligence/competitors')) {
        return jsonResponse({
          organization_id: 'org-1',
          total_count: 1,
          profiles: [
            {
              competitor_id: 'comp-1',
              competitor_name: 'Nordic Audio Co',
              domain: 'nordicaudio.example',
              website_url: 'https://nordicaudio.example',
              source_key: 'shopify_json',
              country_code: 'US',
              target_currency: 'USD',
              strengths: [
                {
                  dimension: 'price_competitiveness',
                  claim: 'Lowest observed price on 1 validated matched product(s).',
                  measured_value: '1/1 matched wins',
                  comparison_context: 'Validated ProductMatchResult peers',
                  evidence: [],
                  caveat: null,
                },
              ],
              weaknesses: [],
              unobserved_indicators: [
                {
                  dimension: 'customer_reviews',
                  reason: 'insufficient_authorized_reviews',
                  note: 'Fewer than 3 authorized customer reviews were collected; review strength/weakness omitted.',
                },
              ],
              metrics_summary: {},
              recent_change_count: 1,
              confidence: buildConfidence(0.75, 'medium'),
              evidence_refs: [],
              limitations: ['Observed sample only.'],
              methodology: 'Module B',
              latest_observed_at: '2026-12-16T09:00:00Z',
            },
          ],
        })
      }
      if (url.includes('/strategic-intelligence/pricing-strategies')) {
        return jsonResponse({
          organization_id: 'org-1',
          total_count: 1,
          strategies: [
            {
              product_id: 'prod-1',
              product_title: 'Studio Headphones M50',
              competitor_id: 'comp-1',
              competitor_name: 'Nordic Audio Co',
              market_country_code: 'US',
              match_group_key: 'match:1',
              strategy_type: 'consider_price_reduction',
              current_observed_price: '249.0000',
              comparison_min_price: '199.0000',
              comparison_median_price: '209.0000',
              comparison_max_price: '249.0000',
              peer_count: 1,
              currency_code: 'USD',
              fx_source: 'frankfurter_live',
              exchange_rate_used: '1.0',
              exchange_rate_timestamp: '2026-12-16T08:00:00Z',
              suggested_price_low: null,
              suggested_price_high: null,
              target_omitted_reason:
                'Numerical target omitted: fewer than 2 validated comparable peer products observed.',
              volatility_cv_percent: '4.20',
              volatility_status: 'moderate',
              price_trend_percent: '-2.50',
              trend_direction: 'falling',
              discount_frequency_ratio: '0.2500',
              latest_discount_percent: null,
              regional_spread_percent: null,
              historical_window_days: 30,
              rationale: 'Price exceeds verified median.',
              confidence: buildConfidence(0.68, 'medium'),
              evidence_refs: [],
              limitations: ['Single-peer check'],
              methodology: 'Module C',
              observed_at: '2026-12-16T09:00:00Z',
            },
          ],
        })
      }
      if (url.includes('/strategic-intelligence/product-positioning')) {
        return jsonResponse({
          organization_id: 'org-1',
          total_count: 1,
          analyses: [
            {
              comparison_key: 'match:1',
              title: 'Studio Headphones M50 positioning',
              equivalence_confidence: 0.94,
              is_validated_match: true,
              equivalence_note: 'Validated equivalent product cohort (94% match confidence).',
              products: [
                {
                  product_id: 'prod-1',
                  title: 'Studio Headphones M50',
                  brand: 'Nordic',
                  competitor_name: 'Nordic Audio Co',
                  availability: 'in_stock',
                  source_url: 'https://nordicaudio.example/p1',
                },
              ],
              feature_matrix: [
                {
                  attribute_key: 'feature:anc',
                  label: 'Active Noise Cancellation',
                  category: 'feature',
                  cells_by_product: {
                    'prod-1': {
                      state: 'explicitly_absent',
                      display_value: 'Explicitly absent',
                      source_note: 'Declared absent',
                    },
                  },
                  gap_classification: 'explicit_gap',
                },
                {
                  attribute_key: 'spec:driver',
                  label: 'Driver Impedance',
                  category: 'specification',
                  cells_by_product: {
                    'prod-1': {
                      state: 'unknown_not_observed',
                      display_value: null,
                      source_note: 'Omitted',
                    },
                  },
                  gap_classification: 'all_unknown',
                },
              ],
              shared_features: [],
              unique_features_by_product: {},
              explicit_gaps_by_product: { 'prod-1': ['Active Noise Cancellation'] },
              unverified_attributes_by_product: { 'prod-1': ['Driver Impedance'] },
              positioning_recommendations: [],
              confidence: buildConfidence(0.82, 'high'),
              evidence_refs: [],
              limitations: [],
              methodology: 'Module D',
            },
          ],
        })
      }
      if (url.includes('/strategic-intelligence/customer-needs')) {
        return jsonResponse({
          organization_id: 'org-1',
          availability_status: 'insufficient_data',
          unavailable_reason:
            'Only 1 written review(s) observed; minimum threshold is 3 written reviews.',
          minimum_sample_threshold: 3,
          total_verified_reviews: 1,
          text_reviews_count: 1,
          summary_source: 'deterministic',
          narrative_summary: null,
          needs: [],
          recurring_complaints: [],
          positive_experiences: [],
          feature_requests: [],
          unmet_needs: [],
          authorized_sources_checked: ['shopify_json'],
          sample_size_limitation: 'Based on 1 collected review observation(s).',
          methodology: 'Module E',
          limitations: ['Insufficient sample size.'],
        })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', mockFetch)

    renderWithAuth(<StrategicOverviewModule />)
    const user = userEvent.setup()

    expect(await screen.findByText('Nordic Audio Co')).toBeInTheDocument()
    expect(screen.getByText(/Unobserved Indicators \(Excluded from Weakness Scoring\)/i)).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Pricing Strategy/i }))
    expect(await screen.findByText('Studio Headphones M50')).toBeInTheDocument()
    expect(
      screen.getByText(/Numerical target omitted: fewer than 2 validated comparable peer/i),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Feature Matrix/i }))
    expect(await screen.findByText('Explicitly Absent')).toBeInTheDocument()
    expect(screen.getByText('Unknown / Not Observed')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Customer Needs/i }))
    expect(
      await screen.findByText(/Insufficient authorized reviews to generalize customer needs/i),
    ).toBeInTheDocument()
  })

  it('allows recommendation status triage and handles executive report creation', async () => {
    const patchSpy = vi.fn()
    const reportSpy = vi.fn()
    const mockFetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'

      if (url.includes('/markets')) {
        return jsonResponse([])
      }
      if (url.includes('/strategic-intelligence/recommendations/rec-1') && method === 'PATCH') {
        patchSpy(JSON.parse(String(init?.body)))
        return jsonResponse({
          id: 'rec-1',
          recommendation_key: 'k1',
          category: 'pricing',
          action_type: 'consider_price_reduction',
          priority: 'high',
          priority_score: 79.5,
          status: 'accepted',
          title: 'Consider Price Reduction: Pro Mic',
          summary: 'Observed price above median.',
          measured_facts: ['Observed: 199.00 USD'],
          ai_rationale: null,
          country_code: 'US',
          competitor_id: null,
          product_id: null,
          confidence: buildConfidence(),
          evidence_refs: [],
          limitations: [],
          methodology: 'Deterministic',
          reviewed_at: '2026-12-16T10:15:00Z',
          review_note: 'Approved for Q1 review',
        })
      }
      if (url.includes('/strategic-intelligence/recommendations')) {
        return jsonResponse({
          organization_id: 'org-1',
          analysis_run_id: 'run-1',
          total_count: 1,
          recommendations: [
            {
              id: 'rec-1',
              recommendation_key: 'k1',
              category: 'pricing',
              action_type: 'consider_price_reduction',
              priority: 'high',
              priority_score: 79.5,
              status: 'open',
              title: 'Consider Price Reduction: Pro Mic',
              summary: 'Observed price above median.',
              measured_facts: ['Observed: 199.00 USD'],
              ai_rationale: null,
              country_code: 'US',
              competitor_id: null,
              product_id: null,
              confidence: buildConfidence(),
              evidence_refs: [],
              limitations: ['Advisory only.'],
              methodology: 'Deterministic',
              reviewed_at: null,
              review_note: null,
            },
          ],
        })
      }
      if (url.includes('/strategic-intelligence/reports') && method === 'POST') {
        reportSpy()
        return jsonResponse(
          {
            id: 'rep-1',
            organization_id: 'org-1',
            analysis_run_id: 'run-1',
            title: 'Q4 Strategic Brief',
            report_type: 'executive_strategy',
            country_code: null,
            target_currency: null,
            window_days: 30,
            executive_summary: 'Deterministic synthesis brief.',
            ai_enhanced: false,
            ai_provider: null,
            ai_model: null,
            overall_confidence: 0.85,
            sections: {},
            markdown_content: '# Q4 Strategic Brief',
            evidence_refs: [],
            limitations: [],
            methodology: 'Deterministic',
            generated_at: '2026-12-16T10:20:00Z',
          },
          201,
        )
      }
      if (url.includes('/strategic-intelligence/reports')) {
        return jsonResponse({ organization_id: 'org-1', total_count: 0, reports: [] })
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', mockFetch)

    renderWithAuth(
      <>
        <RecommendationsModule />
        <ExecutiveReportsModule />
      </>,
    )
    const user = userEvent.setup()

    expect(await screen.findByText('Consider Price Reduction: Pro Mic')).toBeInTheDocument()
    const noteInput = screen.getByLabelText(/Review note for Consider Price Reduction/i)
    await user.type(noteInput, 'Approved for Q1 review')
    await user.click(screen.getByRole('button', { name: /Accept/i }))

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith({
        status: 'accepted',
        review_note: 'Approved for Q1 review',
      })
    })

    await user.type(screen.getByLabelText('Executive report title'), 'Q4 Strategic Brief')
    await user.click(screen.getByRole('button', { name: /Generate Report/i }))
    await waitFor(() => expect(reportSpy).toHaveBeenCalledTimes(1))
  })

  it('exports PDF and renders ExecutiveReportDetailPage cleanly', async () => {
    const pdfExportSpy = vi.fn()
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL: vi.fn(() => 'blob:mock-pdf'),
      revokeObjectURL: vi.fn(),
    })
    HTMLAnchorElement.prototype.click = vi.fn()

    const reportPayload = {
      id: 'rep-42',
      organization_id: 'org-1',
      analysis_run_id: 'run-1',
      title: 'Executive Observatory PDF Brief',
      report_type: 'executive_strategy',
      country_code: 'US',
      target_currency: 'USD',
      window_days: 30,
      executive_summary: 'Verified pricing parity report.',
      ai_enhanced: false,
      ai_provider: null,
      ai_model: null,
      overall_confidence: 0.91,
      sections: {},
      markdown_content: '# Executive Observatory PDF Brief\n- Item A',
      evidence_refs: [
        {
          entity_type: 'product',
          entity_id: 'prod-1',
          label: 'Verified Product Link',
          source_url: 'https://example.com/item-a',
          source_key: 'shopify_json',
          observed_at: '2026-12-16T09:00:00Z',
          confidence: 0.95,
        },
      ],
      limitations: ['Observed US catalog only.'],
      methodology: 'Deterministic',
      generated_at: '2026-12-16T10:30:00Z',
    }

    const mockFetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/reports/rep-42/export?organization_id=org-1&format=pdf')) {
        pdfExportSpy()
        return new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
          status: 200,
          headers: { 'Content-Type': 'application/pdf' },
        })
      }
      if (url.includes('/reports/rep-42')) {
        return jsonResponse(reportPayload)
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', mockFetch)

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <AuthContext.Provider value={AUTH_VALUE}>
          <MemoryRouter initialEntries={['/reports/rep-42']}>
            <Routes>
              <Route path="/reports/:id" element={<ExecutiveReportDetailPage />} />
            </Routes>
          </MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>,
    )
    const user = userEvent.setup()

    expect(await screen.findByText('Executive Observatory PDF Brief')).toBeInTheDocument()
    expect(screen.getByText('Verified pricing parity report.')).toBeInTheDocument()
    expect(screen.getByText('Verified Product Link')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Export PDF/i }))
    await waitFor(() => expect(pdfExportSpy).toHaveBeenCalledTimes(1))
  })

  it('displays explicit error banner when API request fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse({ error: { code: 'SERVER_ERROR', message: 'Synthesis database unavailable' } }, 500),
      ),
    )

    renderWithAuth(<StrategicOverviewModule />)
    expect(await screen.findByText(/Synthesis database unavailable/i)).toBeInTheDocument()
  })
})
