import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ExternalIntelligencePanel } from '@/modules/research/ExternalIntelligencePanel'

const mockGetProviderStatus = vi.fn()
const mockListJobs = vi.fn()
const mockGetJobDetail = vi.fn()
const mockCreateJob = vi.fn()
const mockCancelJob = vi.fn()
const mockRetryJob = vi.fn()
const mockProbeProvider = vi.fn()

vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({
    activeOrganization: { id: 'org-1', name: 'Test Org', role: 'owner' },
  }),
}))

vi.mock('@/services/externalIntelligenceService', () => ({
  externalIntelligenceService: {
    getProviderStatus: (...args: unknown[]) => mockGetProviderStatus(...args),
    listJobs: (...args: unknown[]) => mockListJobs(...args),
    getJobDetail: (...args: unknown[]) => mockGetJobDetail(...args),
    createJob: (...args: unknown[]) => mockCreateJob(...args),
    cancelJob: (...args: unknown[]) => mockCancelJob(...args),
    retryJob: (...args: unknown[]) => mockRetryJob(...args),
    probeProvider: (...args: unknown[]) => mockProbeProvider(...args),
    getExportUrl: (id: string, fmt: string) => `/api/v1/intelligence/research/${id}/export?format=${fmt}`,
  },
}))

function renderPanel() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={qc}>
      <ExternalIntelligencePanel />
    </QueryClientProvider>,
  )
}

describe('ExternalIntelligencePanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockGetProviderStatus.mockResolvedValue([
      {
        provider: 'gemini',
        configured: true,
        status: 'available',
        message: 'Gemini live probe succeeded.',
        latency_ms: 420,
        checked_at: '2026-12-26T10:00:00Z',
        last_error_code: null,
        requests_total: 1,
        errors_total: 0,
        rate_limited_total: 0,
        avg_latency_ms: 420,
        details: {},
      },
      {
        provider: 'tavily',
        configured: false,
        status: 'not_configured',
        message: 'tavily API key is not configured.',
        latency_ms: null,
        checked_at: '2026-12-26T10:00:00Z',
        last_error_code: null,
        requests_total: 0,
        errors_total: 0,
        rate_limited_total: 0,
        avg_latency_ms: 0,
        details: {},
      },
    ])
    mockListJobs.mockResolvedValue([
      {
        id: 'job-1',
        organization_id: 'org-1',
        company_name: 'CompeteX',
        industry: 'Pricing SaaS',
        objective: 'Compare pricing tiers and news',
        competitor_names: ['CompA'],
        competitor_urls: ['https://compa.example.com'],
        status: 'partial_success',
        current_stage: 'done',
        progress_pct: 100,
        attempt_count: 1,
        provider_status: {},
        missing_providers: ['tavily', 'newsapi'],
        warnings: ['tavily not configured'],
        error_summary: null,
        started_at: '2026-12-26T10:00:00Z',
        completed_at: '2026-12-26T10:01:00Z',
        cancelled_at: null,
        created_at: '2026-12-26T10:00:00Z',
        updated_at: '2026-12-26T10:01:00Z',
      },
    ])
    mockGetJobDetail.mockResolvedValue({
      id: 'job-1',
      organization_id: 'org-1',
      company_name: 'CompeteX',
      industry: 'Pricing SaaS',
      objective: 'Compare pricing tiers and news',
      competitor_names: ['CompA'],
      competitor_urls: ['https://compa.example.com'],
      status: 'partial_success',
      current_stage: 'done',
      progress_pct: 100,
      attempt_count: 1,
      provider_status: {},
      missing_providers: ['tavily', 'newsapi'],
      warnings: ['tavily not configured'],
      error_summary: null,
      started_at: '2026-12-26T10:00:00Z',
      completed_at: '2026-12-26T10:01:00Z',
      cancelled_at: null,
      created_at: '2026-12-26T10:00:00Z',
      updated_at: '2026-12-26T10:01:00Z',
      analysis: {
        executive_summary: 'Grounded summary backed by collected pages.',
        swot: {
          strengths: [
            {
              claim: 'Transparent pricing',
              classification: 'verified_fact',
              source_urls: ['https://compa.example.com/pricing'],
            },
          ],
        },
        news_summaries: [
          {
            title: 'CompA expands EU',
            url: 'https://news.example.com/compa-eu',
            source_publisher: 'TechWire',
            published_at: '2026-12-20T09:00:00Z',
            collected_at: '2026-12-26T10:00:30Z',
            short_summary: 'CompA opened EU billing region.',
          },
        ],
      },
      sources: [
        {
          id: 'src-1',
          provider_name: 'firecrawl',
          source_type: 'website_scrape',
          url: 'https://compa.example.com/pricing',
          title: 'CompA Pricing',
          source_domain: 'compa.example.com',
          source_publisher: 'compa.example.com',
          competitor_name: 'CompA',
          search_query: null,
          rank_position: null,
          snippet: 'Pro $99/mo',
          verification_status: 'crawled_unverified',
          content_sha256: 'abc123',
          published_at: null,
          collected_at: '2026-12-26T10:00:20Z',
          metadata: {},
        },
      ],
    })
  })

  it('renders provider statuses, missing-provider warning, grounded SWOT, and citations', async () => {
    renderPanel()
    expect(await screen.findByText('Google Gemini')).toBeInTheDocument()
    expect(screen.getByText('Tavily Search')).toBeInTheDocument()
    expect(await screen.findByText(/Missing Provider \/ Data Quality Warnings/i)).toBeInTheDocument()
    expect(screen.getByText('Grounded summary backed by collected pages.')).toBeInTheDocument()
    expect(screen.getByText('Transparent pricing')).toBeInTheDocument()
    expect(screen.getByText('CompA expands EU')).toBeInTheDocument()
    expect(screen.getByText('CompA Pricing')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /PDF/i })).toHaveAttribute(
      'href',
      '/api/v1/intelligence/research/job-1/export?format=pdf',
    )
  })

  it('validates empty form and submits valid competitor research payload', async () => {
    mockCreateJob.mockResolvedValue({
      id: 'job-2',
      organization_id: 'org-1',
      company_name: 'Acme',
      industry: 'SaaS',
      objective: 'Analyze market',
      competitor_names: ['Beta'],
      competitor_urls: ['https://beta.example.com'],
      status: 'queued',
      current_stage: 'queued',
      progress_pct: 0,
      attempt_count: 0,
      provider_status: {},
      missing_providers: [],
      warnings: [],
      error_summary: null,
      started_at: null,
      completed_at: null,
      cancelled_at: null,
      created_at: '2026-12-26T10:05:00Z',
      updated_at: '2026-12-26T10:05:00Z',
    })
    renderPanel()
    const submit = await screen.findByRole('button', { name: /Launch 5-API Intelligence Run/i })
    fireEvent.click(submit)
    expect(await screen.findByText(/Enter a company name/i)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Company Name'), { target: { value: 'Acme' } })
    fireEvent.change(screen.getByLabelText('Industry'), { target: { value: 'SaaS' } })
    fireEvent.change(screen.getByLabelText(/Competitors/i), { target: { value: 'Beta' } })
    fireEvent.change(screen.getByLabelText(/Competitor Websites/i), {
      target: { value: 'https://beta.example.com' },
    })
    fireEvent.change(screen.getByLabelText('Research Objective'), {
      target: { value: 'Analyze market positioning and pricing' },
    })
    fireEvent.click(submit)

    await waitFor(() => {
      expect(mockCreateJob).toHaveBeenCalledWith({
        organization_id: 'org-1',
        company_name: 'Acme',
        industry: 'SaaS',
        objective: 'Analyze market positioning and pricing',
        competitor_names: ['Beta'],
        competitor_urls: ['https://beta.example.com'],
      })
    })
  })
})
