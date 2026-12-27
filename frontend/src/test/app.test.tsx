import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import { FlaskConical } from 'lucide-react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '@/App'
import { EmptyState } from '@/components/EmptyState'
import { StatCard } from '@/components/StatCard'
import { AuthProvider } from '@/hooks/AuthProvider'
import { createQueryClient } from '@/lib/queryClient'
import { authStorage } from '@/services/apiClient'

function renderAtRoute(initialRoute: string) {
  const queryClient = createQueryClient()
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialRoute]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
}

const mockUserResponse = {
  user: {
    id: 'user-1',
    email: 'analyst@competex.ai',
    full_name: 'Elena Vance',
    is_active: true,
    created_at: '2026-12-14T00:00:00Z',
    updated_at: '2026-12-14T00:00:00Z',
  },
  organizations: [
    {
      id: 'org-1',
      name: 'Vance Intelligence',
      slug: 'vance-intelligence',
      owner_id: 'user-1',
      role: 'owner',
      created_at: '2026-12-14T00:00:00Z',
      updated_at: '2026-12-14T00:00:00Z',
    },
  ],
}

const mockProxyHealth = {
  provider: 'dataimpulse',
  enabled: false,
  configured: false,
  protocol: 'http',
  gateway_host: 'gw.dataimpulse.com',
  rotating_port: 823,
  sticky_port_range: [10000, 20000],
  allowed_countries: ['IN', 'US', 'GB', 'DE'],
  timeout_seconds: 15,
  max_retries: 2,
  max_concurrency: 5,
  health_status: 'unconfigured',
  probe_executed: false,
  checked_at: '2026-12-14T00:00:00Z',
  probe_result: null,
  usage: {
    requests_total: 0,
    requests_succeeded: 0,
    requests_failed: 0,
    last_error: null,
    last_checked_at: null,
  },
}

describe('Observatory components', () => {
  it('renders EmptyState with badge, title, and description', () => {
    render(
      <EmptyState
        icon={FlaskConical}
        badge="Phase 2"
        title="No research collected yet"
        description="Configure a project to begin."
      />,
    )
    expect(screen.getByText('Phase 2')).toBeInTheDocument()
    expect(screen.getByText('No research collected yet')).toBeInTheDocument()
    expect(screen.getByText('Configure a project to begin.')).toBeInTheDocument()
  })

  it('renders StatCard metric and label', () => {
    render(
      <StatCard
        label="Research Projects"
        value={3}
        hint="Scoped to workspace"
        icon={FlaskConical}
      />,
    )
    expect(screen.getByText('Research Projects')).toBeInTheDocument()
    expect(screen.getByText('3')).toBeInTheDocument()
  })
})

describe('Routes and authentication guards', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('redirects unauthenticated users to login page', async () => {
    renderAtRoute('/')
    expect(await screen.findByText('Sign in to CompeteX AI')).toBeInTheDocument()
  })

  it('renders registration route cleanly', async () => {
    renderAtRoute('/register')
    expect(await screen.findByText('Create your workspace')).toBeInTheDocument()
  })

  it.each([
    ['/', 'Dashboard Overview', 'No research projects created yet'],
    ['/research', 'Research Workspace', 'No collection jobs run yet'],
    ['/sources', 'Data Sources', 'No data sources registered yet'],
    ['/competitors', 'Competitors', 'No competitor records have been collected yet'],
    ['/products', 'Product Intelligence', 'Product intelligence has not been collected yet'],
    ['/pricing', 'Price Intelligence', 'Price history series has not been collected yet'],
    ['/reviews', 'Review Intelligence', 'Customer review intelligence has not been collected yet'],
    ['/markets', 'Global Markets', 'No global markets configured yet'],
    ['/insights', 'AI Insights', 'No AI market intelligence briefs generated yet'],
    ['/history', 'Research History', 'Autonomous execution logs are not yet available'],
    ['/settings', 'Settings', 'User Identity'],
  ])(
    'renders authenticated route %s with real empty state',
    async (route, expectedHeading, expectedText) => {
      authStorage.setToken('test-jwt-token')
      vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
        const url = String(input)
        const jsonResponse = (body: unknown) =>
          new Response(JSON.stringify(body), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })

        if (url.endsWith('/auth/me')) {
          return jsonResponse(mockUserResponse)
        }
        if (url.includes('/proxies/health')) {
          return jsonResponse(mockProxyHealth)
        }
        if (url.includes('/health/database')) {
          return jsonResponse({
            service: 'database',
            status: 'healthy',
            latency_ms: 1.5,
            timestamp: '2026-12-14T00:00:00Z',
          })
        }
        if (url.includes('/health/redis')) {
          return jsonResponse({
            service: 'redis',
            status: 'healthy',
            latency_ms: 0.8,
            timestamp: '2026-12-14T00:00:00Z',
          })
        }
        if (url.endsWith('/health')) {
          return jsonResponse({
            status: 'healthy',
            service: 'CompeteX AI',
            version: '0.2.0',
            environment: 'test',
            timestamp: '2026-12-14T00:00:00Z',
          })
        }
        if (url.includes('/intelligence/providers/status')) {
          return jsonResponse({ providers: [] })
        }
        return jsonResponse([])
      })

      renderAtRoute(route)

      await waitFor(
        () => {
          expect(
            screen.getByRole('heading', { level: 1, name: expectedHeading }),
          ).toBeInTheDocument()
        },
        { timeout: 12000 },
      )
      expect(await screen.findByText(expectedText, {}, { timeout: 12000 })).toBeInTheDocument()
    },
  )
})
