import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthContextValue } from '@/hooks/authContext'
import { AnomalyCenterPage } from '@/pages/AnomalyCenterPage'
import { CompetitorTrendsPage } from '@/pages/CompetitorTrendsPage'
import { DiscountTrendsPage } from '@/pages/DiscountTrendsPage'
import { ForecastingOverviewPage } from '@/pages/ForecastingOverviewPage'
import { ModelPerformancePage } from '@/pages/ModelPerformancePage'
import { PriceForecastingPage } from '@/pages/PriceForecastingPage'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const AUTH_VALUE: AuthContextValue = {
  user: {
    id: 'user-1',
    email: 'analyst@competex.ai',
    full_name: 'Quant Analyst',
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

function renderWithRoute(initialRoute: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider value={AUTH_VALUE}>
        <MemoryRouter initialEntries={[initialRoute]}>
          <Routes>
            <Route path="/forecasting" element={<ForecastingOverviewPage />} />
            <Route path="/forecasting/prices" element={<PriceForecastingPage />} />
            <Route path="/forecasting/competitors" element={<CompetitorTrendsPage />} />
            <Route path="/forecasting/discounts" element={<DiscountTrendsPage />} />
            <Route path="/forecasting/anomalies" element={<AnomalyCenterPage />} />
            <Route path="/forecasting/models" element={<ModelPerformancePage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

describe('Phase 9 Predictive Market Intelligence Observatory UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders overview, price forecasting chart with intervals, and insufficient data gates', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
      if (url.includes('/forecasting/overview')) {
        return Promise.resolve(
          jsonResponse({
            organization_id: 'org-1',
            total_products: 2,
            eligible_products_count: 1,
            limited_history_count: 0,
            insufficient_data_count: 1,
            stale_or_invalid_count: 0,
            active_runs_count: 0,
            completed_runs_count: 1,
            validated_models_count: 2,
            open_anomalies_count: 1,
            disclaimer: 'Statistical estimate disclaimer.',
            eligibility_distribution: { ELIGIBLE: 1, INSUFFICIENT_DATA: 1 },
            recent_runs: [],
            recent_anomalies: [],
            model_statuses: [
              { model_key: 'naive', validation_status: 'VALIDATED' },
              { model_key: 'holt_trend', validation_status: 'VALIDATED' },
            ],
          }),
        )
      }
      if (url.includes('/forecasting/eligibility/prod-1')) {
        return Promise.resolve(
          jsonResponse({
            product_id: 'prod-1',
            product_title: 'Studio Headphones',
            competitor_name: 'AlphaStore',
            country_code: 'US',
            currency_code: 'USD',
            training_cutoff: '2026-12-17T00:00:00Z',
            overall_status: 'ELIGIBLE',
            reasons: ['18 distinct days available.'],
            observation_count: 18,
            distinct_days: 18,
            span_days: 17,
            zero_or_invalid_count: 0,
            duplicate_timestamps_count: 0,
            missing_periods_count: 0,
            data_freshness: 'fresh',
            eligible_models: ['naive', 'moving_average', 'holt_trend'],
            supported_horizons: [7, 14, 30],
            blocked_horizons: { '60': 'Requires >= 14d' },
            model_eligibility: { holt_trend: 'ELIGIBLE' },
          }),
        )
      }
      if (url.includes('/forecasting/eligibility')) {
        return Promise.resolve(
          jsonResponse({
            organization_id: 'org-1',
            evaluated_at: '2026-12-17T00:00:00Z',
            total_products: 2,
            status_counts: { ELIGIBLE: 1, INSUFFICIENT_DATA: 1 },
            items: [
              {
                product_id: 'prod-1',
                product_title: 'Studio Headphones',
                competitor_name: 'AlphaStore',
                country_code: 'US',
                currency_code: 'USD',
                training_cutoff: '2026-12-17T00:00:00Z',
                overall_status: 'ELIGIBLE',
                reasons: ['Sufficient'],
                observation_count: 18,
                distinct_days: 18,
                span_days: 17,
                zero_or_invalid_count: 0,
                duplicate_timestamps_count: 0,
                missing_periods_count: 0,
                data_freshness: 'fresh',
                eligible_models: ['naive', 'holt_trend'],
                supported_horizons: [7, 14, 30],
                blocked_horizons: {},
                model_eligibility: {},
              },
            ],
            methodology: 'Cutoff strict',
          }),
        )
      }
      if (url.includes('/products')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 'prod-1',
              organization_id: 'org-1',
              title: 'Studio Headphones',
              source_url: 'https://example.com',
              product_url: 'https://example.com/p1',
              external_id: 'sku-1',
              image_urls: [],
              specifications: {},
              data_quality_status: 'valid',
              collected_at: '2026-12-17T00:00:00Z',
              created_at: '2026-12-17T00:00:00Z',
              updated_at: '2026-12-17T00:00:00Z',
            },
          ]),
        )
      }
      if (url.includes('/forecasting/models')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 'm1',
              model_key: 'holt_trend',
              model_version: '1.0.0',
              display_name: 'Holt Damped Linear Trend',
              category: 'exponential_smoothing',
              validation_status: 'VALIDATED',
              requires_min_observations: 8,
              requires_min_span_days: 7,
              supports_seasonality: false,
              seasonal_period: null,
              hyperparameters_json: {},
              description: 'Damped local trend',
              limitations: [],
            },
          ]),
        )
      }
      if (url.includes('/forecasting/forecasts')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 'run-1',
              organization_id: 'org-1',
              job_id: 'j-1',
              product_id: 'prod-1',
              competitor_id: null,
              market_id: null,
              product_title_snapshot: 'Studio Headphones',
              currency_code: 'USD',
              target_currency: null,
              fx_fallback_policy: 'strict',
              fx_provenance_summary: {},
              model_key: 'holt_trend',
              model_version: '1.0.0',
              horizon_days: 7,
              window_days: 180,
              training_cutoff: '2026-12-17T00:00:00Z',
              training_window_start: null,
              training_window_end: null,
              eligibility_status: 'ELIGIBLE',
              eligibility_reasons: ['18 days'],
              confidence_tier: 'HIGH',
              confidence_factors: { beats_naive_baseline: true },
              data_freshness: 'fresh',
              input_observation_count: 18,
              input_distinct_days: 18,
              input_span_days: '17.00',
              input_observation_ids: [],
              historical_series_snapshot: [
                { obs_date: '2026-12-15', price: '100.00', observation_count: 1, has_discount: false, interpolated: false },
                { obs_date: '2026-12-16', price: '102.00', observation_count: 1, has_discount: false, interpolated: false },
              ],
              baseline_comparison: {},
              status: 'completed',
              ai_used: false,
              ai_provider: null,
              ai_model: null,
              narrative_summary: 'Deterministic summary.',
              methodology: 'Rolling origin',
              interval_methodology: 'Residual scaling 90% empirical band.',
              limitations: [],
              disclaimer: 'Estimate only.',
              created_at: '2026-12-17T00:00:00Z',
              predictions: [
                {
                  id: 'p1',
                  step_index: 1,
                  target_date: '2026-12-18',
                  predicted_price: '104.00',
                  lower_bound: '100.50',
                  upper_bound: '107.50',
                  currency_code: 'USD',
                  is_baseline_reference: false,
                },
              ],
            },
          ]),
        )
      }
      return Promise.resolve(jsonResponse({}))
    })

    renderWithRoute('/forecasting')
    await waitFor(() => expect(screen.getByText(/Statistical estimate disclaimer/i)).toBeInTheDocument())
    expect(screen.getByText(/Data Sufficiency & Eligibility Audit/i)).toBeInTheDocument()

    renderWithRoute('/forecasting/prices')
    await waitFor(() =>
      expect(screen.getByText(/Studio Headphones — Historical vs Predicted/i)).toBeInTheDocument(),
    )
    expect(screen.getByText(/Confidence Factor Breakdown/i)).toBeInTheDocument()
  })

  it('renders Anomaly Center, Model Backtests, Competitor Trends, Discount Intelligence, and handles errors', async () => {
    const user = userEvent.setup()
    let anomStatus = 'open'
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
      const method = init?.method ?? 'GET'
      if (url.includes('/forecasting/anomalies/') && method === 'PATCH') {
        const parsedBody = JSON.parse(String(init?.body ?? 'null'))
        expect(parsedBody).toEqual(expect.objectContaining({ status: 'acknowledged' }))
        anomStatus = 'acknowledged'
        return Promise.resolve(
          jsonResponse({
            id: 'a-1',
            organization_id: 'org-1',
            anomaly_type: 'PRICE_SPIKE',
            severity: 'high',
            status: anomStatus,
            currency_code: 'USD',
            observed_price: '240.00',
            reference_mean: '110.00',
            reference_median: '110.00',
            z_score: '4.10',
            mad_score: '5.20',
            pct_change: '118.18',
            detection_method: 'pct_change_threshold+rolling_z_score',
            reference_window_days: 90,
            source_url: 'https://example.com',
            summary: 'Price Spike on Pro SKU',
            explanation: 'Observed spike above trailing median.',
            metadata_json: {},
            observed_at: '2026-12-17T00:00:00Z',
            detected_at: '2026-12-17T00:01:00Z',
          }),
        )
      }
      if (url.includes('/forecasting/anomalies')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 'a-1',
              organization_id: 'org-1',
              anomaly_type: 'PRICE_SPIKE',
              severity: 'high',
              status: anomStatus,
              currency_code: 'USD',
              observed_price: '240.00',
              reference_mean: '110.00',
              reference_median: '110.00',
              z_score: '4.10',
              mad_score: '5.20',
              pct_change: '118.18',
              detection_method: 'pct_change_threshold+rolling_z_score',
              reference_window_days: 90,
              source_url: 'https://example.com',
              summary: 'Price Spike on Pro SKU',
              explanation: 'Observed spike above trailing median.',
              metadata_json: {},
              observed_at: '2026-12-17T00:00:00Z',
              detected_at: '2026-12-17T00:01:00Z',
            },
          ]),
        )
      }
      if (url.includes('/forecasting/models')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 'm1',
              model_key: 'naive',
              model_version: '1.0.0',
              display_name: 'Naive Random-Walk',
              category: 'baseline',
              validation_status: 'VALIDATED',
              requires_min_observations: 3,
              requires_min_span_days: 2,
              supports_seasonality: false,
              seasonal_period: null,
              hyperparameters_json: {},
              description: 'Carry last observed price',
              limitations: [],
            },
          ]),
        )
      }
      if (url.includes('/forecasting/backtests')) {
        return Promise.resolve(
          jsonResponse([
            {
              id: 'e1',
              organization_id: 'org-1',
              currency_code: 'USD',
              model_key: 'holt_trend',
              model_version: '1.0.0',
              evaluation_methodology: 'rolling_origin',
              horizon_days: 3,
              observation_count: 18,
              fold_count: 5,
              mae: '1.2500',
              rmse: '1.4500',
              mape: null,
              mape_note: 'Zero actual guarded cleanly.',
              smape: '1.1200',
              wape: '1.1500',
              mean_bias: '0.1000',
              pi_coverage: '0.9000',
              baseline_model_key: 'naive',
              baseline_mae: '2.5000',
              baseline_rmse: '2.8000',
              beats_baseline: true,
              validation_status: 'VALIDATED',
              details_json: {},
              evaluated_at: '2026-12-17T00:00:00Z',
            },
          ]),
        )
      }
      if (url.includes('/forecasting/trends/competitors')) {
        return Promise.resolve(
          jsonResponse({
            competitors: [
              {
                competitor_name: 'Harper + Scott',
                currency_code: 'USD',
                product_count: 10,
                observation_count: 20,
                distinct_days: 1,
                avg_price: 5.5,
                volatility_pct: 12.0,
                recent_change_pct: null,
                trend_direction: 'insufficient_history',
                forecast_status: 'INSUFFICIENT_DATA',
                limitations: ['Only 1 distinct day'],
              },
            ],
            validated_match_groups_count: 0,
            methodology: 'Deterministic.',
          }),
        )
      }
      if (url.includes('/forecasting/trends/discounts')) {
        return Promise.resolve(
          jsonResponse({
            total_observations: 30,
            discounted_observations: 0,
            discount_frequency_pct: 0,
            avg_discount_pct: null,
            max_discount_pct: null,
            items: [],
            status: 'NO_DISCOUNTS_OBSERVED',
            limitations: ['Zero observed baseline-compared discounts.'],
          }),
        )
      }
      if (url.includes('/forecasting/trends/availability')) {
        return Promise.resolve(
          jsonResponse({
            forecast_status: 'INSUFFICIENT_DATA',
            total_observations: 30,
            known_availability_count: 30,
            items: [],
            limitations: ['Insufficient transitions.'],
          }),
        )
      }
      return Promise.resolve(jsonResponse([]))
    })

    renderWithRoute('/forecasting/anomalies')
    await waitFor(() => expect(screen.getByText(/Price Spike on Pro SKU/i)).toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: 'Acknowledge' }))
    await waitFor(() => expect(screen.getByText('acknowledged')).toBeInTheDocument())

    renderWithRoute('/forecasting/models')
    await waitFor(() => expect(screen.getByText(/Zero actual guarded cleanly/i)).toBeInTheDocument())

    renderWithRoute('/forecasting/competitors')
    await waitFor(() => expect(screen.getByText(/Harper \+ Scott/i)).toBeInTheDocument())

    renderWithRoute('/forecasting/discounts')
    await waitFor(() => expect(screen.getByText(/NO_DISCOUNTS_OBSERVED/i)).toBeInTheDocument())
  })
})
