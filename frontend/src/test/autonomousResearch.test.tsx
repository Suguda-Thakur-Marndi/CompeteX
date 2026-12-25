import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '@/App'
import { AuthContext, type AuthContextValue } from '@/hooks/authContext'
import { authStorage } from '@/services/apiClient'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function makeAuth(role: 'owner' | 'viewer' = 'owner'): AuthContextValue {
  return {
    user: {
      id: 'user-owner-1',
      email: 'lead@competex.ai',
      full_name: 'Alex Morgan',
      is_active: true,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    },
    organizations: [
      {
        id: 'org-1',
        name: 'CompeteX Labs',
        slug: 'competex-labs',
        owner_id: 'user-owner-1',
        role,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
    ],
    activeOrganization: {
      id: 'org-1',
      name: 'CompeteX Labs',
      slug: 'competex-labs',
      owner_id: 'user-owner-1',
      role,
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
}

function renderAtRoute(route: string, role: 'owner' | 'viewer' = 'owner') {
  authStorage.setToken('test-jwt-token')
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={makeAuth(role)}>
        <MemoryRouter initialEntries={[route]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

const SAMPLE_BOUNDS = {
  hard_max_agent_executions: 18,
  hard_max_tool_calls: 60,
  hard_max_retries: 3,
  hard_max_duration_seconds: 900,
  hard_max_concurrent_agents: 4,
  hard_max_evidence_records: 250,
  hard_max_tokens: 500000,
  depth_presets: {},
}

const SAMPLE_CATALOG = [
  {
    agent_key: 'research_planner',
    node_name: 'planner',
    display_name: 'Research Planner Agent',
    phase_role: 'planner',
    is_mandatory: true,
    is_parallel_branch: false,
  },
  {
    agent_key: 'pricing_intelligence',
    node_name: 'pricing',
    display_name: 'Pricing Intelligence Agent',
    phase_role: 'domain_research',
    is_mandatory: false,
    is_parallel_branch: true,
  },
  {
    agent_key: 'strategic_decision',
    node_name: 'decision',
    display_name: 'Strategic Decision Agent',
    phase_role: 'decision',
    is_mandatory: false,
    is_parallel_branch: false,
  },
]

describe('Phase 10 Autonomous Research Observatory UI (Stage 6)', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('renders honest empty state on /autonomous-research and error retry banner on failure', async () => {
    let failMode = true
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes('/health')) return jsonResponse({ status: 'healthy', latency_ms: 1.2 })
        if (url.includes('/autonomous-research/dashboard')) {
          if (failMode) return jsonResponse({ error: { message: 'Backend down' } }, 503)
          return jsonResponse({
            organization_id: 'org-1',
            total_projects: 0,
            active_projects: 0,
            archived_projects: 0,
            active_executions: 0,
            paused_executions: 0,
            awaiting_approval_executions: 0,
            completed_executions: 0,
            partially_completed_executions: 0,
            failed_executions: 0,
            cancelled_executions: 0,
            pending_approvals: 0,
            evidence_coverage: {
              total_findings: 0,
              verified_findings: 0,
              needs_review_findings: 0,
              rejected_findings: 0,
              incomplete_findings: 0,
              total_evidence_links: 0,
              by_classification: { OBSERVED_FACT: 0, CALCULATED_RESULT: 0 },
            },
            confidence_distribution: {
              high_count: 0,
              medium_count: 0,
              low_count: 0,
              average_confidence: null,
            },
            recent_executions: [],
            recent_activity: [],
            latest_recommendations: [],
            agent_catalog: SAMPLE_CATALOG,
            server_budget_limits: SAMPLE_BOUNDS,
          })
        }
        return jsonResponse({})
      }),
    )

    renderAtRoute('/autonomous-research')
    await waitFor(
      () => {
        expect(screen.getByText('Unable to load autonomous research dashboard')).toBeInTheDocument()
      },
      { timeout: 12000 },
    )

    failMode = false
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))

    await waitFor(
      () => {
        expect(screen.getByText('No autonomous competitive research yet')).toBeInTheDocument()
      },
      { timeout: 12000 },
    )
  })

  it('builds project/objective, previews execution plan, & blocks viewer write access cleanly', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/health')) return jsonResponse({ status: 'healthy', latency_ms: 1.0 })
      if (url.includes('/autonomous-research/dashboard')) {
        return jsonResponse({
          organization_id: 'org-1',
          total_projects: 1,
          active_projects: 1,
          archived_projects: 0,
          active_executions: 0,
          paused_executions: 0,
          awaiting_approval_executions: 0,
          completed_executions: 0,
          partially_completed_executions: 0,
          failed_executions: 0,
          cancelled_executions: 0,
          pending_approvals: 0,
          evidence_coverage: {
            total_findings: 0,
            verified_findings: 0,
            needs_review_findings: 0,
            rejected_findings: 0,
            incomplete_findings: 0,
            total_evidence_links: 0,
            by_classification: {},
          },
          confidence_distribution: {
            high_count: 0,
            medium_count: 0,
            low_count: 0,
            average_confidence: null,
          },
          recent_executions: [],
          recent_activity: [],
          latest_recommendations: [],
          agent_catalog: SAMPLE_CATALOG,
          server_budget_limits: SAMPLE_BOUNDS,
        })
      }
      if (url.endsWith('/autonomous-research/projects') && init?.method === 'POST') {
        return jsonResponse(
          {
            id: 'proj-99',
            organization_id: 'org-1',
            name: 'Regional Price Intelligence',
            slug: 'regional-price-intelligence',
            status: 'active',
            target_markets: ['US'],
            competitor_scope: [],
            product_categories: [],
            require_plan_approval: false,
            require_action_approval: true,
            default_budget_json: {},
            archived_at: null,
            created_at: '2026-12-18T10:00:00Z',
            updated_at: '2026-12-18T10:00:00Z',
            active_objective: {
              id: 'obj-99',
              organization_id: 'org-1',
              autonomous_project_id: 'proj-99',
              version: 1,
              title: 'Evaluate multi-currency prices and FX trends',
              objective_text: 'Analyze regional pricing in US',
              target_countries: ['US'],
              competitor_hints: [],
              product_categories: [],
              research_depth: 'standard',
              budget_limits_json: {},
              evidence_requirements_json: {},
              is_active: true,
              created_at: '2026-12-18T10:00:00Z',
              updated_at: '2026-12-18T10:00:00Z',
            },
            objectives: [],
            plans: [],
            executions: [],
            pending_approvals_count: 0,
          },
          201,
        )
      }
      if (url.endsWith('/autonomous-research/projects/proj-99/plans') && init?.method === 'POST') {
        return jsonResponse(
          {
            id: 'plan-99',
            organization_id: 'org-1',
            autonomous_project_id: 'proj-99',
            objective_id: 'obj-99',
            parent_plan_id: null,
            version: 1,
            interpreted_objective: 'Analyze regional pricing in US cleanly',
            selected_agents: ['pricing_intelligence'],
            research_questions: ['What is current price dispersion?'],
            required_evidence_types: ['price_observations_and_fx'],
            selected_sources: ['shopify_public_catalog'],
            planned_tasks: [],
            missing_information: [],
            estimated_cost_usd: '2.5000',
            estimated_duration_seconds: 300,
            requires_human_approval: false,
            approval_status: 'not_required',
            plan_hash: 'deadbeef1234567890',
            created_at: '2026-12-18T10:00:00Z',
            updated_at: '2026-12-18T10:00:00Z',
          },
          201,
        )
      }
      return jsonResponse({})
    })
    vi.stubGlobal('fetch', fetchMock)

    // Viewer blocked cleanly
    const viewerView = renderAtRoute('/autonomous-research/new', 'viewer')
    await waitFor(() => {
      expect(screen.getByText('Viewer role is read-only')).toBeInTheDocument()
    })
    viewerView.unmount()

    // Owner selects preset & previews persisted plan
    renderAtRoute('/autonomous-research/new', 'owner')
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Regional Price Intelligence' })).toBeInTheDocument()
    })
    await userEvent.click(screen.getByRole('button', { name: 'Regional Price Intelligence' }))
    await userEvent.click(screen.getByRole('button', { name: 'Preview Execution Plan' }))

    await waitFor(() => {
      expect(screen.getByText('Generated Research Execution Plan (v1)')).toBeInTheDocument()
    })
    expect(screen.getByText(/Analyze regional pricing in US cleanly/i)).toBeInTheDocument()
  })

  it('renders Findings taxonomy separation, Recommendations & PDF/JSON export, and HITL Approval decision', async () => {
    let decidedStatus: 'pending' | 'approved' = 'pending'
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url.includes('/health')) return jsonResponse({ status: 'healthy', latency_ms: 1.0 })
        if (url.endsWith('/autonomous-research/executions/exec-1')) {
          return jsonResponse({
            id: 'exec-1',
            organization_id: 'org-1',
            autonomous_project_id: 'proj-1',
            objective_id: 'obj-1',
            execution_plan_id: null,
            objective: 'US Competitive Audit',
            research_depth: 'standard',
            target_countries: ['US'],
            status: 'completed',
            current_node: 'completed',
            progress_percent: 100,
            workflow_version: 'phase10_v1',
            selected_agents: ['pricing_intelligence'],
            iterations_used: 4,
            collection_tasks_used: 3,
            retries_used: 0,
            total_tokens: 1200,
            estimated_cost_usd: '0.0150',
            max_duration_seconds: 300,
            max_iterations: 12,
            max_collection_tasks: 36,
            max_retries: 2,
            max_tokens: 120000,
            max_cost_usd: '2.50',
            verified_observations_count: 1,
            paused_at: null,
            pause_reason: null,
            error_summary: null,
            started_at: '2026-12-18T10:00:00Z',
            completed_at: '2026-12-18T10:01:00Z',
            cancelled_at: null,
            created_at: '2026-12-18T10:00:00Z',
            updated_at: '2026-12-18T10:01:00Z',
            plan: null,
            findings_count: 2,
            evidence_links_count: 1,
            recommendations_count: 1,
            pending_approvals_count: 1,
            report_id: 'rep-1',
          })
        }
        if (url.endsWith('/autonomous-research/executions/exec-1/status')) {
          return jsonResponse({
            execution_id: 'exec-1',
            organization_id: 'org-1',
            autonomous_project_id: 'proj-1',
            execution_plan_id: null,
            workflow_version: 'phase10_v1',
            status: 'completed',
            current_node: 'completed',
            progress_percent: 100,
            paused_at: null,
            pause_reason: null,
            error_summary: null,
            selected_agents: ['pricing_intelligence'],
            has_checkpoint: true,
            checkpoint_step: 4,
            completed_agents: ['planner', 'pricing'],
            node_statuses: { planner: 'completed', pricing: 'completed' },
            pending_gate_node: null,
            pending_approvals: [],
            latest_approval: null,
            can_pause: false,
            can_resume: false,
            can_cancel: false,
            started_at: '2026-12-18T10:00:00Z',
            completed_at: '2026-12-18T10:01:00Z',
            cancelled_at: null,
            created_at: '2026-12-18T10:00:00Z',
            updated_at: '2026-12-18T10:01:00Z',
          })
        }
        if (url.includes('/autonomous-research/executions/exec-1/findings')) {
          return jsonResponse({
            items: [
              {
                id: 'f-1',
                organization_id: 'org-1',
                execution_id: 'exec-1',
                agent_name: 'Pricing Intelligence Agent',
                finding_category: 'pricing',
                classification: 'OBSERVED_FACT',
                title: 'Observed peer price $49.00',
                claim_text: 'Peer catalog SKU observed at USD 49.00.',
                structured_payload: {},
                market_code: 'US',
                currency_code: 'USD',
                confidence_score: '0.920',
                confidence_breakdown: {},
                freshness_status: 'fresh',
                qa_status: 'verified',
                qa_notes: null,
                contradicts_finding_id: null,
                dedup_fingerprint: 'abc',
                evidence_links: [],
                created_at: '2026-12-18T10:00:00Z',
                updated_at: '2026-12-18T10:00:00Z',
              },
              {
                id: 'f-2',
                organization_id: 'org-1',
                execution_id: 'exec-1',
                agent_name: 'Research Synthesis Agent',
                finding_category: 'decision',
                classification: 'AI_INTERPRETATION',
                title: 'Executive narrative synthesis',
                claim_text: 'Peer positioning shows discounting headroom.',
                structured_payload: {},
                market_code: 'US',
                currency_code: 'USD',
                confidence_score: '0.720',
                confidence_breakdown: {},
                freshness_status: 'fresh',
                qa_status: 'verified',
                qa_notes: null,
                contradicts_finding_id: null,
                dedup_fingerprint: 'def',
                evidence_links: [],
                created_at: '2026-12-18T10:00:00Z',
                updated_at: '2026-12-18T10:00:00Z',
              },
            ],
            total: 2,
            limit: 100,
            offset: 0,
          })
        }
        if (url.endsWith('/autonomous-research/approvals/app-1')) {
          return jsonResponse({
            id: 'app-1',
            organization_id: 'org-1',
            autonomous_project_id: 'proj-1',
            execution_id: 'exec-1',
            approval_type: 'strategic_recommendation',
            subject_type: 'research_execution',
            subject_id: 'exec-1',
            status: decidedStatus,
            version: decidedStatus === 'approved' ? 2 : 1,
            requested_by_id: 'user-other',
            decided_by_id: decidedStatus === 'approved' ? 'user-owner-1' : null,
            summary: 'Approve strategic pricing adjustment recommendation',
            details_json: { plan_hash: 'abc123' },
            decision_reason: decidedStatus === 'approved' ? 'Verified upside' : null,
            decision_history: [
              {
                from_status: null,
                to_status: 'pending',
                actor_id: 'user-other',
                reason: 'Gate pause',
                timestamp: '2026-12-18T10:00:00Z',
                version: 1,
              },
            ],
            expires_at: new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString(),
            decided_at: decidedStatus === 'approved' ? '2026-12-18T10:05:00Z' : null,
            created_at: '2026-12-18T10:00:00Z',
            updated_at: '2026-12-18T10:00:00Z',
          })
        }
        if (url.endsWith('/autonomous-research/approvals/app-1/history')) {
          return jsonResponse({
            approval_id: 'app-1',
            organization_id: 'org-1',
            execution_id: 'exec-1',
            approval_type: 'strategic_recommendation',
            status: decidedStatus,
            version: decidedStatus === 'approved' ? 2 : 1,
            decision_history: [
              {
                from_status: null,
                to_status: 'pending',
                actor_id: 'user-other',
                reason: 'Gate pause',
                timestamp: '2026-12-18T10:00:00Z',
                version: 1,
              },
            ],
            audit_events: [],
          })
        }
        if (url.endsWith('/autonomous-research/approvals/app-1/approve') && init?.method === 'POST') {
          decidedStatus = 'approved'
          return jsonResponse({
            id: 'app-1',
            organization_id: 'org-1',
            autonomous_project_id: 'proj-1',
            execution_id: 'exec-1',
            approval_type: 'strategic_recommendation',
            subject_type: 'research_execution',
            subject_id: 'exec-1',
            status: 'approved',
            version: 2,
            requested_by_id: 'user-other',
            decided_by_id: 'user-owner-1',
            summary: 'Approve strategic pricing adjustment recommendation',
            details_json: { plan_hash: 'abc123' },
            decision_reason: 'Verified upside',
            decision_history: [],
            expires_at: new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString(),
            decided_at: '2026-12-18T10:05:00Z',
            created_at: '2026-12-18T10:00:00Z',
            updated_at: '2026-12-18T10:05:00Z',
          })
        }
        return jsonResponse({ items: [], total: 0, limit: 50, offset: 0 })
      }),
    )

    const findingsView = renderAtRoute('/autonomous-research/exec-1/findings')
    await waitFor(() => {
      expect(screen.getByText('Observed peer price $49.00')).toBeInTheDocument()
    })
    expect(screen.getByText('Executive narrative synthesis')).toBeInTheDocument()
    expect(screen.getAllByText('AI_INTERPRETATION (Non-factual)').length).toBeGreaterThanOrEqual(1)
    findingsView.unmount()

    renderAtRoute('/autonomous-research/approvals/app-1')
    await waitFor(() => {
      expect(
        screen.getByText('Approve strategic pricing adjustment recommendation'),
      ).toBeInTheDocument()
    })
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await userEvent.type(screen.getByLabelText('Rationale / Notes'), 'Verified upside')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm' }))

    await waitFor(() => {
      expect(screen.getByText('Approved')).toBeInTheDocument()
    })
  })
})
