import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthContextValue } from '@/hooks/authContext'
import { AutonomousResearchPanel } from '@/modules/research/AutonomousResearchPanel'
import { ResearchHistoryModule } from '@/modules/research/ResearchHistoryModule'
import type {
  AgentActivityResponse,
  ResearchExecution,
  ResearchExecutionDetail,
} from '@/types/agentResearch'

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
    full_name: 'Analyst User',
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
  organizations: [
    {
      id: 'org-1',
      name: 'CompeteX Lab',
      slug: 'competex-lab',
      owner_id: 'user-1',
      role: 'owner',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    },
  ],
  activeOrganization: {
    id: 'org-1',
    name: 'CompeteX Lab',
    slug: 'competex-lab',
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

function renderWithProviders(ui: React.ReactElement, route = '/research') {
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

const SAMPLE_EXECUTION: ResearchExecution = {
  id: 'exec-100',
  organization_id: 'org-1',
  project_id: null,
  created_by_id: 'user-1',
  objective: 'Benchmark specialty coffee roasters across US and DE',
  category: 'Beverages',
  brand_or_product: 'NordicRoast',
  target_countries: ['US', 'DE'],
  research_depth: 'standard',
  target_urls: [],
  status: 'completed',
  current_node: 'completed',
  progress_percent: 100,
  langgraph_thread_id: 'thread-100',
  model_provider: 'gemini',
  model_name: 'gemini-2.5-flash',
  max_duration_seconds: 300,
  max_iterations: 14,
  max_collection_tasks: 6,
  max_retries: 2,
  max_tokens: 120000,
  max_cost_usd: '2.50',
  iterations_used: 8,
  collection_tasks_used: 2,
  retries_used: 0,
  prompt_tokens: 900,
  completion_tokens: 350,
  total_tokens: 1250,
  estimated_cost_usd: '0.0005',
  verified_observations_count: 6,
  review_availability_status: 'unavailable',
  error_summary: null,
  idempotency_key: null,
  follow_up_interval_hours: null,
  next_scheduled_at: null,
  started_at: '2026-12-14T10:00:00Z',
  completed_at: '2026-12-14T10:01:00Z',
  cancelled_at: null,
  created_at: '2026-12-14T10:00:00Z',
  updated_at: '2026-12-14T10:01:00Z',
}

const SAMPLE_DETAIL: ResearchExecutionDetail = {
  ...SAMPLE_EXECUTION,
  review_summary_payload: {
    availability_status: 'unavailable',
    unavailable_reason: 'No authorized review connector returned reviews for these SKUs.',
    authorized_sources_checked: ['open_food_facts'],
    review_count: 0,
    average_rating: null,
    sentiment_breakdown: {},
    positive_themes: [],
    negative_themes: [],
    repeated_complaints: [],
    feature_requests: [],
    satisfaction_summary: 'Review data unavailable; no synthetic reviews created.',
    observations: [],
    source_references: [],
  },
  pricing_summary_payload: {
    summary: 'Preserved native USD and EUR pricing without synthetic conversion.',
    snapshots: [
      {
        price_observation_id: 'price-1',
        product_id: 'prod-1',
        product_title: 'NordicRoast Espresso 250g',
        country_code: 'US',
        currency_code: 'USD',
        latest_price: '18.50',
        original_price: null,
        is_discounted: false,
        min_price: '18.50',
        max_price: '18.50',
        observation_count: 1,
        availability: 'InStock',
        shipping_info: null,
        conversion_status: 'native',
        source_url: 'https://prices.openfoodfacts.org/products/1',
        observed_at: '2026-12-14T10:00:30Z',
      },
    ],
    anomalies: [],
  },
  qa_summary_payload: null,
  plan: {
    id: 'plan-1',
    execution_id: 'exec-100',
    product_category: 'Beverages',
    interpreted_objective: 'Benchmark coffee roasters in US and DE using open_food_facts.',
    target_countries: ['US', 'DE'],
    research_depth: 'standard',
    required_data_types: ['competitors', 'products', 'pricing'],
    selected_sources: ['open_food_facts'],
    planned_tasks: [],
    unsupported_requests: [],
    estimated_tasks_count: 2,
    created_at: '2026-12-14T10:00:01Z',
    updated_at: '2026-12-14T10:00:01Z',
  },
  agent_runs: [
    {
      id: 'run-1',
      execution_id: 'exec-100',
      agent_name: 'Research Planner Agent',
      node_name: 'planner',
      attempt_number: 1,
      status: 'completed',
      current_task: 'Planned 2 bounded collection tasks',
      progress_percent: 15,
      model_provider: 'gemini',
      model_name: 'gemini-2.5-flash',
      prompt_tokens: 150,
      completion_tokens: 50,
      total_tokens: 200,
      estimated_cost_usd: '0.0001',
      duration_ms: 420,
      input_summary: {},
      output_summary: {},
      error_message: null,
      started_at: '2026-12-14T10:00:01Z',
      completed_at: '2026-12-14T10:00:02Z',
      created_at: '2026-12-14T10:00:01Z',
    },
  ],
  events: [
    {
      id: 'ev-1',
      execution_id: 'exec-100',
      agent_run_id: 'run-1',
      agent_name: 'Research Planner Agent',
      event_type: 'completed',
      message: 'Planned 2 collection tasks across US and DE',
      details: null,
      created_at: '2026-12-14T10:00:02Z',
    },
  ],
  discovered_competitors: [
    {
      id: 'comp-1',
      execution_id: 'exec-100',
      competitor_id: null,
      market_id: null,
      name: 'NordicRoast Co',
      competitor_type: 'brand',
      domain: 'nordicroast.example.org',
      website_url: 'https://nordicroast.example.org',
      categories: ['Beverages'],
      confidence_score: '0.94',
      qa_status: 'verified',
      discovery_rationale: 'Observed directly on Open Prices listings.',
      source_key: 'open_food_facts',
      source_url: 'https://prices.openfoodfacts.org/products/1',
      created_at: '2026-12-14T10:00:10Z',
    },
  ],
  product_matches: [],
  insights: [
    {
      id: 'ins-1',
      execution_id: 'exec-100',
      insight_type: 'pricing',
      title: 'US Espresso Price Benchmark',
      summary: 'NordicRoast Espresso retails at 18.50 USD on open_food_facts.',
      measured_facts: ['Recorded price 18.50 USD in US market.'],
      interpretations: ['Mid-tier specialty positioning in North America.'],
      confidence_score: '0.91',
      qa_status: 'verified',
      countries_covered: ['US'],
      supporting_product_ids: ['prod-1'],
      supporting_price_ids: ['price-1'],
      created_at: '2026-12-14T10:00:50Z',
    },
  ],
  evidence_references: [
    {
      id: 'ref-1',
      execution_id: 'exec-100',
      collection_job_id: null,
      raw_evidence_id: null,
      product_id: 'prod-1',
      price_observation_id: 'price-1',
      source_key: 'open_food_facts',
      source_url: 'https://prices.openfoodfacts.org/products/1',
      entity_type: 'price_observation',
      entity_id: 'price-1',
      evidence_summary: '18.50 USD observation',
      captured_at: '2026-12-14T10:00:30Z',
      created_at: '2026-12-14T10:00:30Z',
    },
  ],
}

describe('Phase 3 Autonomous Multi-Agent Research UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('submits autonomous research objective and displays real agent telemetry and results', async () => {
    const user = userEvent.setup()
    let executions: ResearchExecution[] = [SAMPLE_EXECUTION]
    const postedPayloads: Array<Record<string, unknown>> = []

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString()
      const method = init?.method ?? 'GET'

      if (url.endsWith('/markets')) {
        return jsonResponse([
          {
            id: 'mkt-us',
            code: 'US',
            name: 'United States',
            country_code: 'US',
            currency_code: 'USD',
            region: 'North America',
            is_active: true,
          },
          {
            id: 'mkt-de',
            code: 'DE',
            name: 'Germany',
            country_code: 'DE',
            currency_code: 'EUR',
            region: 'Europe',
            is_active: true,
          },
        ])
      }
      if (url.includes('/projects')) return jsonResponse([])
      if (url.includes('/products')) return jsonResponse([])
      if (
        url.includes('/agent-research') &&
        method === 'POST' &&
        !url.includes('/cancel') &&
        !url.includes('/resume')
      ) {
        const bodyObj = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>
        postedPayloads.push(bodyObj)
        const created: ResearchExecution = {
          ...SAMPLE_EXECUTION,
          id: 'exec-101',
          objective: String(bodyObj.objective ?? ''),
          status: 'queued',
          progress_percent: 0,
        }
        executions = [created, ...executions]
        return jsonResponse(created, 202)
      }
      if (url.includes('/agent-research/exec-100/agents') || url.includes('/agent-research/exec-101/agents')) {
        const activity: AgentActivityResponse = {
          execution_id: 'exec-100',
          status: 'completed',
          current_node: 'completed',
          progress_percent: 100,
          agent_runs: SAMPLE_DETAIL.agent_runs,
          events: SAMPLE_DETAIL.events,
        }
        return jsonResponse(activity)
      }
      if (url.includes('/agent-research/exec-100') || url.includes('/agent-research/exec-101')) {
        return jsonResponse(SAMPLE_DETAIL)
      }
      if (url.includes('/agent-research')) {
        return jsonResponse(executions)
      }
      return jsonResponse([])
    })

    renderWithProviders(<AutonomousResearchPanel />, '/research')

    // Verify existing telemetry, agent runs, and insights render honestly
    expect(await screen.findByText('Research Planner Agent')).toBeInTheDocument()
    expect(screen.getByText('US Espresso Price Benchmark')).toBeInTheDocument()
    expect(screen.getByText('Measured Facts')).toBeInTheDocument()
    expect(screen.getByText('Interpretations')).toBeInTheDocument()

    // Check honest unavailable review tab without fabricated reviews
    await user.click(screen.getByRole('tab', { name: /Reviews/i }))
    expect(
      await screen.findByText('No authorized review connector returned reviews for these SKUs.'),
    ).toBeInTheDocument()

    // Fill objective and submit a new research request
    const objectiveBox = screen.getByLabelText(/Research Objective/i)
    await user.type(objectiveBox, 'Compare artisan olive oil bottles in US and DE')
    await user.click(screen.getByRole('button', { name: /Start Research/i }))

    await waitFor(() => {
      expect(postedPayloads).toHaveLength(1)
    })
    expect(postedPayloads[0]?.objective).toBe('Compare artisan olive oil bottles in US and DE')
    expect(postedPayloads[0]?.organization_id).toBe('org-1')
  })

  it('renders populated autonomous research history entries cleanly', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString()
      if (url.includes('/agent-research')) return jsonResponse([SAMPLE_EXECUTION])
      if (url.includes('/projects')) return jsonResponse([])
      return jsonResponse([])
    })

    renderWithProviders(<ResearchHistoryModule />, '/history')

    expect(
      await screen.findByText('Benchmark specialty coffee roasters across US and DE'),
    ).toBeInTheDocument()
    expect(screen.getByText('US, DE')).toBeInTheDocument()
    expect(screen.getByText('6')).toBeInTheDocument()
  })
})
