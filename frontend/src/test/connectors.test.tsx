import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthContextValue } from '@/hooks/authContext'
import { ConnectorDetailPage } from '@/pages/ConnectorDetailPage'
import { ConnectorMarketplacePage } from '@/pages/ConnectorMarketplacePage'
import { DataCoveragePage } from '@/pages/DataCoveragePage'
import { ProductMatchingPage } from '@/pages/ProductMatchingPage'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const AUTH_VALUE: AuthContextValue = {
  user: {
    id: 'user-1',
    email: 'operator@competex.ai',
    full_name: 'Operator One',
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

function renderWithRouter(initialEntry: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={AUTH_VALUE}>
        <MemoryRouter initialEntries={[initialEntry]}>
          <Routes>
            <Route path="/connectors" element={<ConnectorMarketplacePage />} />
            <Route path="/connectors/:id" element={<ConnectorDetailPage />} />
            <Route path="/data-coverage" element={<DataCoveragePage />} />
            <Route path="/product-matching" element={<ProductMatchingPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

describe('Phase 8 Global Data & Connector Observatory UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders Connector Marketplace with lifecycle badges, masked credentials, and config modal', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url =
        typeof input === 'string' ? input : input instanceof Request ? input.url : input.toString()
      const method = init?.method || 'GET'
      if (url.includes('/connectors/registry')) {
        return Promise.resolve(
          jsonResponse([
            {
              connector_key: 'serpapi_shopping',
              provider_name: 'SerpApi',
              name: 'SerpApi Commercial Shopping Intelligence',
              category: 'search_shopping',
              base_url: 'https://serpapi.com',
              documentation_url: 'https://serpapi.com/google-shopping-api',
              supported_countries: ['IN', 'US', 'GB', 'DE'],
              supported_data_categories: ['search_shopping', 'products', 'prices'],
              capabilities: {},
              auth_requirements: ['api_key'],
              permission_requirements: 'Requires commercial SerpApi api_key.',
              rate_limit_rpm: 30,
              freshness_sla_hours: 12,
              requires_target_url: false,
              supports_reviews: false,
              supports_individual_reviews: false,
              license_notes: '',
              version: '1.0.0',
              org_lifecycle_state: 'PERMISSION_REQUIRED',
              configured_count: 1,
            },
          ]),
        )
      }
      if (url.includes('/connectors/configurations') && method === 'GET') {
        return Promise.resolve(
          jsonResponse([
            {
              id: '11111111-1111-1111-1111-111111111111',
              organization_id: 'org-1',
              connector_key: 'serpapi_shopping',
              research_source_id: null,
              market_id: null,
              name: 'SerpApi US Feed',
              enabled: true,
              lifecycle_state: 'PERMISSION_REQUIRED',
              config_settings: {},
              has_credentials: true,
              credential_hint: 'api_key:***9900',
              allowed_domains: [],
              custom_rate_limit_rpm: null,
              freshness_window_hours: 24,
              last_tested_at: null,
              last_synced_at: null,
              last_error: null,
              policy: {
                id: 'pol-1',
                connector_key: 'serpapi_shopping',
                permission_granted: false,
                permission_evidence_note: null,
                allowed_domains: [],
                allowed_countries: ['US'],
                allowed_categories: ['search_shopping'],
                license_type: null,
                attribution_required: true,
                retention_days: 365,
                respects_robots_txt: true,
                proxy_allowed: false,
                updated_at: '2026-12-17T00:00:00Z',
              },
              created_at: '2026-12-17T00:00:00Z',
              updated_at: '2026-12-17T00:00:00Z',
            },
          ]),
        )
      }
      return Promise.resolve(jsonResponse({}))
    })

    renderWithRouter('/connectors')
    await waitFor(() => expect(screen.getByText('SerpApi US Feed')).toBeInTheDocument())
    expect(screen.getByText('api_key:***9900')).toBeInTheDocument()
    expect(screen.getAllByText('PERMISSION REQUIRED').length).toBeGreaterThanOrEqual(1)

    await user.click(screen.getByRole('button', { name: 'Configure Provider' }))
    expect(screen.getByText('Configure SerpApi')).toBeInTheDocument()
  })

  it('renders Connector Detail, executes Test Connection and Manual Sync', async () => {
    const user = userEvent.setup()
    const cfgId = '22222222-2222-2222-2222-222222222222'
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url =
        typeof input === 'string' ? input : input instanceof Request ? input.url : input.toString()
      const method = init?.method || 'GET'
      if (url.includes('/connectors/registry')) return Promise.resolve(jsonResponse([]))
      if (url.endsWith(`/configurations/${cfgId}/test`) || url.includes(`/configurations/${cfgId}/test?`)) {
        return Promise.resolve(
          jsonResponse({
            id: 'hc-1',
            configuration_id: cfgId,
            status: 'ACTIVE',
            healthy: true,
            latency_ms: 42,
            http_status: 200,
            message: 'Shopify /products.json verified',
            details: {},
            checked_at: '2026-12-17T01:00:00Z',
          }),
        )
      }
      if (url.includes(`/configurations/${cfgId}/sync`) && method === 'POST') {
        return Promise.resolve(
          jsonResponse({
            id: 'sr-1',
            organization_id: 'org-1',
            configuration_id: cfgId,
            collection_job_id: null,
            market_id: null,
            connector_key: 'shopify_public_catalog',
            trigger_type: 'manual',
            status: 'completed',
            idempotency_key: null,
            target_url: null,
            query: null,
            freshness_skipped: false,
            items_discovered: 3,
            items_normalized: 3,
            prices_recorded: 3,
            reviews_recorded: 0,
            matches_created: 0,
            errors_count: 0,
            error_summary: null,
            provenance_summary: {},
            started_at: '2026-12-17T01:00:00Z',
            completed_at: '2026-12-17T01:00:02Z',
            cancelled_at: null,
            created_at: '2026-12-17T01:00:00Z',
            events: [],
          }),
        )
      }
      if (url.includes(`/configurations/${cfgId}/health`)) return Promise.resolve(jsonResponse([]))
      if (url.includes('/connectors/sync-runs')) return Promise.resolve(jsonResponse([]))
      return Promise.resolve(
        jsonResponse({
          id: cfgId,
          organization_id: 'org-1',
          connector_key: 'shopify_public_catalog',
          research_source_id: null,
          market_id: null,
          name: 'Figma Storefront',
          enabled: true,
          lifecycle_state: 'ACTIVE',
          config_settings: { target_url: 'https://store.figma.com/products.json' },
          has_credentials: false,
          credential_hint: null,
          allowed_domains: ['store.figma.com'],
          custom_rate_limit_rpm: null,
          freshness_window_hours: 24,
          last_tested_at: '2026-12-17T00:00:00Z',
          last_synced_at: null,
          last_error: null,
          policy: {
            id: 'pol-2',
            connector_key: 'shopify_public_catalog',
            permission_granted: true,
            permission_evidence_note: null,
            allowed_domains: ['store.figma.com'],
            allowed_countries: ['US'],
            allowed_categories: ['products', 'prices'],
            license_type: null,
            attribution_required: true,
            retention_days: 365,
            respects_robots_txt: true,
            proxy_allowed: false,
            updated_at: '2026-12-17T00:00:00Z',
          },
          created_at: '2026-12-17T00:00:00Z',
          updated_at: '2026-12-17T00:00:00Z',
        }),
      )
    })

    renderWithRouter(`/connectors/${cfgId}`)
    await waitFor(() => expect(screen.getByText('Figma Storefront')).toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: 'Test Connection' }))
    await waitFor(() => expect(screen.getByText(/Shopify \/products.json verified/)).toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: 'Run Sync Now' }))
    await waitFor(() => expect(screen.getByText(/Sync completed: 3 products/)).toBeInTheDocument())
  })

  it('renders Global Data Coverage and Cross-Source Product Matching review approval', async () => {
    const user = userEvent.setup()
    let reviewed = false
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url =
        typeof input === 'string' ? input : input instanceof Request ? input.url : input.toString()
      if (url.includes('/connectors/coverage')) {
        return Promise.resolve(
          jsonResponse({
            organization_id: 'org-1',
            global_availability_state: 'PARTIALLY_AVAILABLE',
            summary: {
              products_count: 10,
              competitors_count: 3,
              prices_count: 10,
              reviews_count: 0,
              duplicate_gtin_rate: 0.1,
              sync_failure_rate: 0.0,
              trust_score: 0.78,
              trust_components: { source_reliability: 1.0, freshness_ratio: 1.0 },
              methodology: 'Deterministic quality breakdown',
              freshness: { fresh: 10, aging: 0, stale: 0 },
              missing_fields_audit: { missing_reviews: 10 },
              missing_data_explanations: ['No customer review observations collected yet.'],
            },
            markets: [
              {
                market_id: 'mkt-us',
                country_code: 'US',
                country_name: 'United States',
                primary_currency: 'USD',
                supported_languages: ['en'],
                timezone: 'America/New_York',
                availability_state: 'AVAILABLE',
                product_count: 10,
                price_count: 10,
                competitor_count: 3,
                review_count: 0,
                enabled_connectors: ['shopify_public_catalog'],
                fresh_ratio: 1.0,
                last_observed_at: '2026-12-17T00:00:00Z',
                explanations: [],
              },
            ],
            sources: [],
            categories: [],
            products: [],
            merchants: [],
          }),
        )
      }
      if (url.includes('/product-matches/') && url.endsWith('/review') && init?.method === 'PATCH') {
        reviewed = true
        return Promise.resolve(
          jsonResponse({
            id: 'pm-1',
            organization_id: 'org-1',
            primary_product_id: 'p-1',
            candidate_product_id: 'p-2',
            classification: 'EXACT_MATCH',
            review_status: 'approved',
            confidence_score: 0.98,
            matched_identifiers: ['gtin:0123456789012'],
            conflicts: [],
            evidence_summary: {},
            methodology: 'deterministic-entity-resolution-v1',
            reviewed_by_id: 'user-1',
            reviewed_at: '2026-12-17T01:00:00Z',
            review_note: null,
            primary_product: {
              id: 'p-1',
              title: 'Lamp A',
              brand: 'Lumina',
              gtin: '0123456789012',
              sku: null,
              model_number: null,
              source_id: 's1',
              product_url: 'https://a.example',
            },
            candidate_product: {
              id: 'p-2',
              title: 'Lamp A Shop',
              brand: 'Lumina',
              gtin: '0123456789012',
              sku: null,
              model_number: null,
              source_id: 's2',
              product_url: 'https://b.example',
            },
            created_at: '2026-12-17T00:00:00Z',
            updated_at: '2026-12-17T01:00:00Z',
          }),
        )
      }
      return Promise.resolve(
        jsonResponse([
          {
            id: 'pm-1',
            organization_id: 'org-1',
            primary_product_id: 'p-1',
            candidate_product_id: 'p-2',
            classification: 'EXACT_MATCH',
            review_status: reviewed ? 'approved' : 'pending_review',
            confidence_score: 0.98,
            matched_identifiers: ['gtin:0123456789012'],
            conflicts: ['voltage conflict'],
            evidence_summary: {},
            methodology: 'deterministic-entity-resolution-v1',
            reviewed_by_id: null,
            reviewed_at: null,
            review_note: null,
            primary_product: {
              id: 'p-1',
              title: 'Lamp A',
              brand: 'Lumina',
              gtin: '0123456789012',
              sku: null,
              model_number: null,
              source_id: 's1',
              product_url: 'https://a.example',
            },
            candidate_product: {
              id: 'p-2',
              title: 'Lamp A Shop',
              brand: 'Lumina',
              gtin: '0123456789012',
              sku: null,
              model_number: null,
              source_id: 's2',
              product_url: 'https://b.example',
            },
            created_at: '2026-12-17T00:00:00Z',
            updated_at: '2026-12-17T00:00:00Z',
          },
        ]),
      )
    })

    const { unmount } = renderWithRouter('/data-coverage')
    await waitFor(() => expect(screen.getByText('United States', { exact: false })).toBeInTheDocument())
    expect(screen.getByText('No customer review observations collected yet.')).toBeInTheDocument()
    unmount()

    renderWithRouter('/product-matching')
    await waitFor(() => expect(screen.getByText('EXACT MATCH')).toBeInTheDocument())
    expect(screen.getByText('voltage conflict')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve Match' }))
    await waitFor(() => expect(screen.getByText('approved')).toBeInTheDocument())
  })
})
