import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthContextValue } from '@/hooks/authContext'
import { CompetitorsModule } from '@/modules/competitors/CompetitorsModule'
import { DashboardOverviewModule } from '@/modules/dashboard/DashboardOverviewModule'
import { InsightsModule } from '@/modules/insights/InsightsModule'
import { MarketOpportunitiesModule } from '@/modules/opportunities/MarketOpportunitiesModule'
import { PricingModule } from '@/modules/pricing/PricingModule'
import { ProductsModule } from '@/modules/products/ProductsModule'
import { ReviewsModule } from '@/modules/reviews/ReviewsModule'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const AUTH_VALUE: AuthContextValue = {
  user: {
    id: 'user-1',
    email: 'analyst@competex.test',
    full_name: 'Elena Vance',
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
  organizations: [
    {
      id: 'org-1',
      name: 'Vance Intelligence',
      slug: 'vance-intel',
      owner_id: 'user-1',
      role: 'owner',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    },
  ],
  activeOrganization: {
    id: 'org-1',
    name: 'Vance Intelligence',
    slug: 'vance-intel',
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

function renderWithAuth(ui: React.ReactElement, route = '/') {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={AUTH_VALUE}>
        <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

function buildAnalyticsMockFetch(refreshSpy?: () => void) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes('/analytics/refresh') && init?.method === 'POST') {
      refreshSpy?.()
      return jsonResponse({ organization_id: 'org-1', status: 'scheduled', message: 'Scheduled' })
    }
    if (url.includes('/markets')) {
      return jsonResponse([
        {
          id: 'm-us',
          code: 'US',
          name: 'United States',
          country_code: 'US',
          currency_code: 'USD',
          region: 'North America',
          is_active: true,
        },
      ])
    }
    if (url.includes('/products/') && url.includes('/prices')) {
      return jsonResponse([
        {
          id: 'po-1',
          product_id: 'p-1',
          market_id: 'm-us',
          market_code: 'US',
          price_amount: '80.0000',
          original_price_amount: '100.0000',
          currency_code: 'USD',
          is_discounted: true,
          conversion_status: 'native',
          data_quality_status: 'valid',
          observed_at: '2026-12-13T12:00:00Z',
          source_url: 'https://alphagear.example/aerobuds',
        },
      ])
    }
    if (url.includes('/analytics/pricing/history')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 2,
        limit: 200,
        offset: 0,
        target_currency: null,
        observations: [],
        pricing_index: [
          { date: '2026-12-12', currency_code: 'USD', index_value: '100.0000', constituents_count: 1 },
          { date: '2026-12-13', currency_code: 'USD', index_value: '80.0000', constituents_count: 1 },
        ],
        methodology: 'Normalized Base 100',
      })
    }
    if (url.includes('/analytics/pricing')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 1,
        limit: 50,
        offset: 0,
        target_currency: 'USD',
        zero_price_observations_count: 0,
        missing_price_products_count: 0,
        missing_price_products: [],
        fx_quotes_used: [
          {
            from_currency: 'EUR',
            to_currency: 'USD',
            rate: '1.25000000',
            fx_source: 'Frankfurter API v2 (Blended)',
            rate_timestamp: '2026-12-14T16:00:00Z',
            observation_date: '2026-12-14',
            provider_key: 'blended',
            rate_type: 'blended',
            api_version: 'v2',
            is_available: true,
            unavailable_reason: null,
          },
        ],
        summaries: [
          {
            product_id: 'p-1',
            product_title: 'AeroBuds Pro ANC',
            brand: 'AeroSound',
            competitor_id: 'c-1',
            competitor_name: 'Alpha Gear',
            country_code: 'US',
            currency_code: 'USD',
            match_group_key: 'gtin:012345',
            current_price: '80.0000',
            lowest_price: '80.0000',
            highest_price: '100.0000',
            average_price: '90.0000',
            median_price: '90.0000',
            price_range: '20.0000',
            original_price: '100.0000',
            discount_percent: '20.00',
            price_change_amount: '-20.0000',
            price_change_percent: '-20.00',
            is_zero_price: false,
            observation_count: 2,
            availability: 'in_stock',
            latest_observed_at: '2026-12-13T12:00:00Z',
            data_freshness: 'fresh',
            target_currency: 'USD',
            converted_current_price: '80.0000',
            conversion_status: 'native',
            fx_source: null,
            exchange_rate_used: null,
            exchange_rate_timestamp: null,
            source_url: 'https://alphagear.example/aerobuds',
          },
          {
            product_id: 'p-2',
            product_title: 'EuroBuds Pro',
            brand: 'EuroAudio',
            competitor_id: 'c-2',
            competitor_name: 'Beta Audio',
            country_code: 'DE',
            currency_code: 'EUR',
            match_group_key: 'gtin:012345',
            current_price: '100.0000',
            lowest_price: '100.0000',
            highest_price: '100.0000',
            average_price: '100.0000',
            median_price: '100.0000',
            price_range: '0.0000',
            original_price: null,
            discount_percent: null,
            price_change_amount: null,
            price_change_percent: null,
            is_zero_price: false,
            observation_count: 1,
            availability: 'in_stock',
            latest_observed_at: '2026-12-13T12:00:00Z',
            data_freshness: 'fresh',
            target_currency: 'USD',
            converted_current_price: '125.0000',
            converted_display_price: '125.00',
            conversion_status: 'converted',
            fx_source: 'Frankfurter API v2 (Blended)',
            exchange_rate_used: '1.25000000',
            exchange_rate_timestamp: '2026-12-14T16:00:00Z',
            exchange_rate_date: '2026-12-14',
            fx_rate_type: 'blended',
            fx_provider_key: 'blended',
            source_url: 'https://euroaudio.example/eurobuds',
          },
        ],
        competitor_differences: [],
        country_differences: [],
        methodology: 'Decimal pricing methodology',
      })
    }
    if (url.includes('/analytics/reviews')) {
      return jsonResponse({
        organization_id: 'org-1',
        availability_status: 'available',
        unavailable_reason: null,
        authorized_sources_checked: ['permitted_jsonld'],
        total_reviews: 4,
        average_rating: 3.5,
        rating_distribution: { '1': 0, '2': 2, '3': 0, '4': 1, '5': 1 },
        sentiment_distribution: { positive: 2, neutral: 0, negative: 2, unknown: 0 },
        topics: [
          {
            topic_key: 'battery_life',
            topic_label: 'Battery Life',
            mention_count: 2,
            positive_count: 0,
            neutral_count: 0,
            negative_count: 2,
            is_feature_request: true,
            is_repeated_complaint: true,
            avg_rating: 2.0,
            sample_excerpts: ['Battery drains fast during travel.'],
            source_urls: ['https://alphagear.example/aerobuds'],
            product_ids: ['p-1'],
            competitor_ids: ['c-1'],
          },
        ],
        repeated_complaints: [
          {
            topic_key: 'battery_life',
            topic_label: 'Battery Life',
            mention_count: 2,
            positive_count: 0,
            neutral_count: 0,
            negative_count: 2,
            is_feature_request: true,
            is_repeated_complaint: true,
            avg_rating: 2.0,
            sample_excerpts: ['Battery drains fast during travel.'],
            source_urls: ['https://alphagear.example/aerobuds'],
            product_ids: ['p-1'],
            competitor_ids: ['c-1'],
          },
        ],
        feature_requests: [
          {
            product_id: 'p-1',
            product_title: 'AeroBuds Pro ANC',
            excerpt: 'Wish they add wireless charging case.',
            source_url: 'https://alphagear.example/aerobuds',
          },
        ],
        sentiment_trends: [
          { date: '2026-12-12', positive: 1, neutral: 0, negative: 2, total: 3 },
        ],
        competitor_comparisons: [
          {
            competitor_id: 'c-1',
            competitor_name: 'Alpha Gear',
            review_count: 4,
            average_rating: 3.5,
            positive_count: 2,
            neutral_count: 0,
            negative_count: 2,
          },
        ],
        observations: [
          {
            product_id: 'p-1',
            product_title: 'AeroBuds Pro ANC',
            competitor_name: 'Alpha Gear',
            country_code: 'US',
            source_key: 'permitted_jsonld',
            source_url: 'https://alphagear.example/aerobuds',
            rating_value: 2,
            review_text: 'Battery drains fast during travel.',
            author: 'Alex',
            published_at: '2026-12-12T10:00:00Z',
            sentiment: 'negative',
          },
        ],
        limit: 50,
        offset: 0,
        methodology: 'Deterministic keyword & rating classification',
        limitations: ['Analyzed 4 collected observation(s); sample does not represent all buyers.'],
      })
    }
    if (url.includes('/analytics/competitors')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 1,
        limit: 50,
        offset: 0,
        target_currency: null,
        benchmarks: [
          {
            competitor_id: 'c-1',
            competitor_name: 'Alpha Gear',
            domain: 'alphagear.example',
            website_url: 'https://alphagear.example',
            source_key: 'permitted_jsonld',
            catalog_breadth: 3,
            categories_count: 2,
            categories: ['Headphones', 'Accessories'],
            variants_count: 1,
            spec_completeness_ratio: '0.8500',
            specification_keys: ['battery_hours'],
            currency_code: 'USD',
            avg_price: '80.0000',
            min_price: '80.0000',
            max_price: '80.0000',
            price_position_rank: 1,
            price_position_label: 'lowest_observed',
            avg_rating: '4.20',
            rating_count: 3,
            availability_rate: '1.0000',
            countries_covered: ['US'],
            historical_price_changes: 2,
            latest_observed_at: '2026-12-13T12:00:00Z',
            data_freshness: 'fresh',
            product_ids: ['p-1'],
          },
        ],
        methodology: 'Deterministic benchmark',
        limitations: ['Catalog counts never infer market share.'],
      })
    }
    if (url.includes('/analytics/product-comparison')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 1,
        limit: 20,
        offset: 0,
        comparisons: [
          {
            comparison_key: 'explicit:selection',
            comparison_basis: 'explicit_selection',
            title: 'AeroBuds Comparison (2 items)',
            products: [
              {
                product_id: 'p-1',
                title: 'AeroBuds Pro US',
                brand: 'AeroSound',
                model_number: 'AB-PRO',
                sku: 'SKU-1',
                gtin: '0123456789012',
                competitor_name: 'Alpha Gear',
                country_code: 'US',
                source_key: 'permitted_jsonld',
                source_url: 'https://alphagear.example/p1',
                availability: 'in_stock',
                latest_price: {
                  price_amount: '80.0000',
                  currency_code: 'USD',
                  converted_price_amount: null,
                  target_currency: null,
                  fx_source: null,
                  observed_at: '2026-12-13T12:00:00Z',
                },
                avg_rating: '4.2',
                rating_count: 3,
                warranty_info: '24 months',
                features: ['ANC'],
                variants: [],
                specifications: { weight_g: '52' },
              },
              {
                product_id: 'p-2',
                title: 'AeroBuds Pro DE',
                brand: 'AeroSound',
                model_number: 'AB-PRO',
                sku: 'SKU-2',
                gtin: '0123456789012',
                competitor_name: 'Beta Audio',
                country_code: 'DE',
                source_key: 'merchant_product_feed',
                source_url: 'https://betaaudio.example/p2',
                availability: 'out_of_stock',
                latest_price: null,
                avg_rating: null,
                rating_count: null,
                warranty_info: null,
                features: [],
                variants: [],
                specifications: {},
              },
            ],
            attribute_rows: [
              {
                attribute_key: 'spec:weight_g',
                label: 'weight_g',
                status: 'partial_missing',
                values_by_product: { 'p-1': '52', 'p-2': 'missing' },
              },
            ],
            shared_attributes: {},
            differing_attributes: {},
            missing_attributes_by_product: { 'p-1': [], 'p-2': ['weight_g'] },
          },
        ],
        methodology: 'Deterministic side-by-side matrix',
      })
    }
    if (url.includes('/analytics/opportunities')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 1,
        limit: 50,
        offset: 0,
        opportunities: [
          {
            opportunity_type: 'repeated_negative_review',
            title: 'Unresolved Customer Friction: Battery Life',
            description: '2 of 4 reviews cited negative battery sentiment.',
            country_code: 'US',
            confidence_score: 0.85,
            data_freshness: 'fresh',
            supporting_observations: ['2 negative battery mentions observed'],
            competitor_references: [{ competitor_name: 'Alpha Gear' }],
            product_references: [{ product_id: 'p-1', title: 'AeroBuds Pro US' }],
            evidence_urls: ['https://alphagear.example/p1'],
            limitations: ['Does NOT measure customer demand or unit sales.'],
            observed_at: '2026-12-13T12:00:00Z',
          },
        ],
        methodology: 'Deterministic rules',
        limitations: ['Supply-side observations only.'],
      })
    }
    if (url.includes('/analytics/insights')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 1,
        limit: 50,
        offset: 0,
        insights: [
          {
            id: 'ins-1',
            source_layer: 'market_analysis_agent',
            execution_id: 'ex-1',
            insight_type: 'pricing_strategy',
            title: 'Cross-Market Matched Price Gap',
            summary: 'Alpha Gear offers lower USD entry pricing than Beta Audio EUR.',
            measured_facts: ['Alpha Gear USD latest observed: 80.00 USD'],
            interpretations: ['Promotional pricing positions Alpha aggressively in US.'],
            supporting_evidence_refs: [{ url: 'https://alphagear.example/p1' }],
            confidence_score: '0.880',
            quality_status: 'verified',
            data_limitations: ['Sampled listings only; omits local tax.'],
            countries_covered: ['US', 'DE'],
            generated_at: '2026-12-14T10:00:00Z',
          },
        ],
      })
    }
    if (url.includes('/analytics/data-quality')) {
      return jsonResponse({
        organization_id: 'org-1',
        overall_trust_score: '0.8400',
        trust_tier: 'high',
        latest_collected_at: '2026-12-13T12:00:00Z',
        components: {
          source_reliability: '1.0000',
          observation_freshness: '0.9000',
          metadata_completeness: '0.8000',
          match_confidence: '0.9000',
          conflict_free_ratio: '0.8500',
        },
        observation_counts: {
          products: 2,
          price_observations: 3,
          raw_evidence_records: 2,
          collection_jobs: 1,
          failed_jobs: 0,
          product_matches_validated: 1,
          product_matches_total: 1,
          products_with_reviews: 1,
        },
        freshness_breakdown: { fresh: 2, aging: 0, stale: 0, unknown: 0 },
        missing_information: { missing_price: 1, missing_reviews: 1 },
        conflicting_sources: { conflicting_gtin_count: 1, conflicting_gtins: ['0123456789012'] },
        methodology: 'Weighted trust formula',
        limitations: ['Trust does not substitute for manual inspection.'],
      })
    }
    if (url.includes('/products')) {
      return jsonResponse([
        {
          id: 'p-1',
          organization_id: 'org-1',
          external_id: 'alpha-1',
          title: 'AeroBuds Pro US',
          brand: 'AeroSound',
          data_quality_status: 'valid',
          collected_at: '2026-12-13T12:00:00Z',
        },
        {
          id: 'p-2',
          organization_id: 'org-1',
          external_id: 'beta-1',
          title: 'AeroBuds Pro DE',
          brand: 'AeroSound',
          data_quality_status: 'valid',
          collected_at: '2026-12-13T12:00:00Z',
        },
      ])
    }
    if (url.includes('/health')) {
      return jsonResponse({ status: 'healthy', service: 'api' })
    }
    return jsonResponse([])
  })
}

describe('Phase 4 Competitive Intelligence Modules', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('renders Pricing Intelligence with FX provenance, positioning table, and historical index', async () => {
    vi.stubGlobal('fetch', buildAnalyticsMockFetch())
    const user = userEvent.setup()
    renderWithAuth(<PricingModule />, '/pricing')

    await waitFor(() => {
      expect(screen.getByText(/FX Data Source & Reference Rates:/i)).toBeInTheDocument()
      expect(screen.getAllByText(/Frankfurter API v2 \(Blended\)/i).length).toBeGreaterThanOrEqual(1)
      expect(screen.getByText(/Competitive Price Positioning Metrics/i)).toBeInTheDocument()
      expect(screen.getByText(/80\.00 USD/i)).toBeInTheDocument()
      expect(screen.getByText(/≈ 125\.00 USD/i)).toBeInTheDocument()
    })

    await user.click(screen.getByRole('button', { name: /FX: Frankfurter API v2 \(Blended\)/i }))
    await waitFor(() => {
      expect(screen.getByText('Original Price')).toBeInTheDocument()
      expect(screen.getByText('Converted Price')).toBeInTheDocument()
      expect(screen.getByText('Reference Exchange Rate')).toBeInTheDocument()
      expect(screen.getByText('Exchange Rate Date')).toBeInTheDocument()
      expect(screen.getByText('FX Data Source')).toBeInTheDocument()
    })
  })

  it('renders Review Intelligence topics, repeated complaints, and limitations', async () => {
    vi.stubGlobal('fetch', buildAnalyticsMockFetch())
    renderWithAuth(<ReviewsModule />, '/reviews')

    await waitFor(() => {
      expect(screen.getAllByText('3.50 / 5').length).toBeGreaterThanOrEqual(1)
      expect(screen.getAllByText('Battery Life').length).toBeGreaterThanOrEqual(1)
      expect(screen.getByText(/Wish they add wireless charging case/i)).toBeInTheDocument()
    })
  })

  it('renders Side-by-Side Competitor Benchmarks', async () => {
    vi.stubGlobal('fetch', buildAnalyticsMockFetch())
    renderWithAuth(<CompetitorsModule />, '/competitors')

    await waitFor(() => {
      expect(screen.getByText(/Side-by-Side Competitor Benchmarks/i)).toBeInTheDocument()
      expect(screen.getByText('Alpha Gear')).toBeInTheDocument()
      expect(screen.getByText('lowest_observed')).toBeInTheDocument()
    })
  })

  it('renders Product Feature Comparison flagging missing specifications', async () => {
    vi.stubGlobal('fetch', buildAnalyticsMockFetch())
    const user = userEvent.setup()
    renderWithAuth(<ProductsModule />, '/products')

    await waitFor(() => {
      expect(screen.getByLabelText('Compare AeroBuds Pro US')).toBeInTheDocument()
    })
    await user.click(screen.getByLabelText('Compare AeroBuds Pro US'))
    await user.click(screen.getByLabelText('Compare AeroBuds Pro DE'))
    await waitFor(() => {
      expect(screen.getByText(/Side-by-Side Product Feature Comparison/i)).toBeInTheDocument()
      expect(screen.getByText('missing')).toBeInTheDocument()
    })
  })

  it('renders Market Opportunities and AI Strategic Briefs', async () => {
    vi.stubGlobal('fetch', buildAnalyticsMockFetch())
    renderWithAuth(<MarketOpportunitiesModule />, '/opportunities')
    await waitFor(() => {
      expect(screen.getByText(/Unresolved Customer Friction: Battery Life/i)).toBeInTheDocument()
      expect(screen.getByText(/85% conf/i)).toBeInTheDocument()
    })

    renderWithAuth(<InsightsModule />, '/insights')
    await waitFor(() => {
      expect(screen.getByText(/Cross-Market Matched Price Gap/i)).toBeInTheDocument()
      expect(screen.getByText('Measured Facts')).toBeInTheDocument()
      expect(screen.getByText('Interpretations')).toBeInTheDocument()
    })
  })

  it('renders Intelligence Coverage & Trust Overview and triggers Refresh Analytics', async () => {
    const refreshSpy = vi.fn()
    vi.stubGlobal('fetch', buildAnalyticsMockFetch(refreshSpy))
    const user = userEvent.setup()
    renderWithAuth(<DashboardOverviewModule />, '/')

    await waitFor(() => {
      expect(screen.getByText(/Intelligence Coverage & Trust Overview/i)).toBeInTheDocument()
      expect(screen.getByText(/Trust: HIGH \(84%\)/i)).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: /Refresh Analytics/i }))
    await waitFor(() => {
      expect(refreshSpy).toHaveBeenCalledTimes(1)
    })
  })
})
