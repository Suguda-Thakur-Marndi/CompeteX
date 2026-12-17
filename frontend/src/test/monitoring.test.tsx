import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, type AuthContextValue } from '@/hooks/authContext'
import { AlertCenterModule } from '@/modules/alerts/AlertCenterModule'
import { ChangeIntelligenceModule } from '@/modules/changes/ChangeIntelligenceModule'
import { MonitoringCenterModule } from '@/modules/monitoring/MonitoringCenterModule'
import { MonitoringDetailModule } from '@/modules/monitoring/MonitoringDetailModule'
import { NotificationSettingsModule } from '@/modules/notifications/NotificationSettingsModule'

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

function renderWithAuth(ui: React.ReactElement, route = '/monitoring') {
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

function buildMonitoringMockFetch(spies?: {
  createMonitor?: () => void
  pauseMonitor?: () => void
  ackAlert?: () => void
  resolveAlert?: () => void
  savePrefs?: () => void
}) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'

    if (url.includes('/monitoring/mon-1/pause') && method === 'POST') {
      spies?.pauseMonitor?.()
      return jsonResponse({ id: 'mon-1', status: 'paused', enabled: false })
    }
    if (url.includes('/monitoring/mon-1') && method === 'GET') {
      return jsonResponse({
        configuration: {
          id: 'mon-1',
          organization_id: 'org-1',
          market_id: 'm-us',
          created_by_id: 'user-1',
          name: 'Daily Espresso Watch',
          target_type: 'source_catalog',
          target_identifiers: ['https://merchant.example/feed.xml'],
          selected_sources: ['merchant_product_feed'],
          frequency: 'daily',
          enabled: true,
          status: 'active',
          auto_research_enabled: true,
          timeout_seconds: 180,
          max_retries: 2,
          next_run_at: '2026-12-15T10:00:00Z',
          last_run_at: '2026-12-14T10:00:00Z',
          last_success_at: '2026-12-14T10:00:00Z',
          last_error_summary: null,
          is_locked: false,
          created_at: '2026-12-14T08:00:00Z',
          updated_at: '2026-12-14T10:00:00Z',
        },
        recent_executions: [
          {
            id: 'mex-1',
            organization_id: 'org-1',
            monitoring_config_id: 'mon-1',
            status: 'completed',
            trigger_mode: 'scheduled',
            attempts: 1,
            max_attempts: 2,
            collection_job_ids: ['cj-1'],
            changes_detected_count: 1,
            alerts_generated_count: 1,
            research_triggered_count: 1,
            source_health: { merchant_product_feed: 'ok' },
            error_summary: null,
            started_at: '2026-12-14T10:00:00Z',
            completed_at: '2026-12-14T10:00:20Z',
            cancelled_at: null,
            created_at: '2026-12-14T10:00:00Z',
          },
        ],
        checkpoints: [
          {
            id: 'ckpt-1',
            monitoring_config_id: 'mon-1',
            target_key: 'product:p-1',
            product_id: 'p-1',
            last_price_amount: '140.0000',
            last_currency_code: 'USD',
            last_availability: 'in_stock',
            last_title: 'Espresso Grinder Pro',
            last_source_status: 'ok',
            last_observed_at: '2026-12-14T10:00:00Z',
            source_url: 'https://merchant.example/grinder',
            evidence_ref: 'obs-1',
            updated_at: '2026-12-14T10:00:00Z',
          },
        ],
        recent_changes: [],
      })
    }
    if (url.includes('/monitoring') && method === 'POST') {
      const parsed = JSON.parse(String(init?.body ?? 'null'))
      expect(typeof parsed).toBe('object')
      expect(parsed).not.toBeNull()
      spies?.createMonitor?.()
      return jsonResponse(
        {
          id: 'mon-2',
          organization_id: 'org-1',
          name: 'New Price Watch',
          target_type: 'product',
          target_identifiers: [],
          selected_sources: [],
          frequency: 'daily',
          enabled: true,
          status: 'active',
          auto_research_enabled: false,
          timeout_seconds: 180,
          max_retries: 2,
          next_run_at: '2026-12-15T10:00:00Z',
          last_run_at: null,
          last_success_at: null,
          last_error_summary: null,
          is_locked: false,
          created_at: '2026-12-14T12:00:00Z',
          updated_at: '2026-12-14T12:00:00Z',
        },
        201,
      )
    }
    if (url.includes('/monitoring')) {
      return jsonResponse([
        {
          id: 'mon-1',
          organization_id: 'org-1',
          market_id: 'm-us',
          created_by_id: 'user-1',
          name: 'Daily Espresso Watch',
          target_type: 'source_catalog',
          target_identifiers: ['https://merchant.example/feed.xml'],
          selected_sources: ['merchant_product_feed'],
          frequency: 'daily',
          enabled: true,
          status: 'active',
          auto_research_enabled: true,
          timeout_seconds: 180,
          max_retries: 2,
          next_run_at: '2026-12-15T10:00:00Z',
          last_run_at: '2026-12-14T10:00:00Z',
          last_success_at: '2026-12-14T10:00:00Z',
          last_error_summary: null,
          is_locked: false,
          created_at: '2026-12-14T08:00:00Z',
          updated_at: '2026-12-14T10:00:00Z',
        },
      ])
    }
    if (url.includes('/changes')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 1,
        limit: 100,
        offset: 0,
        changes: [
          {
            id: 'chg-1',
            organization_id: 'org-1',
            monitoring_config_id: 'mon-1',
            monitoring_execution_id: 'mex-1',
            target_id: 'p-1',
            target_type: 'product',
            product_id: 'p-1',
            competitor_id: null,
            market_id: 'm-us',
            change_category: 'pricing',
            change_type: 'price_decreased',
            severity: 'high',
            previous_value: { price_amount: '200.0000', currency_code: 'USD' },
            new_value: { price_amount: '140.0000', currency_code: 'USD' },
            absolute_diff: '-60.0000',
            percentage_diff: '-30.00',
            currency_code: 'USD',
            fx_source: 'Frankfurter API v2 (Blended)',
            exchange_rate_used: '0.80000000',
            exchange_rate_timestamp: '2026-12-14T10:00:00Z',
            exchange_rate_date: '2026-12-14',
            fx_rate_type: 'blended',
            fx_provider_key: 'blended',
            source_url: 'https://merchant.example/grinder',
            evidence_ref: 'obs-1',
            observation_timestamp: '2026-12-14T10:00:00Z',
            detected_at: '2026-12-14T10:00:05Z',
            confidence: '0.980',
            verification_status: 'verified',
            summary: 'Espresso Grinder Pro price decreased from 200.00 USD to 140.00 USD (-30.00%).',
            created_at: '2026-12-14T10:00:05Z',
          },
        ],
      })
    }
    if (url.includes('/alerts/rules')) {
      return jsonResponse([
        {
          id: 'rule-1',
          organization_id: 'org-1',
          monitoring_config_id: 'mon-1',
          rule_name: 'Price Drop >= 10%',
          target_type: null,
          target_id: null,
          change_category: 'pricing',
          change_type: null,
          threshold_value: '10.0000',
          comparison_method: 'pct_drop_gte',
          severity_override: null,
          cooldown_minutes: 60,
          enabled: true,
          auto_trigger_research: true,
          notification_channels: ['in_app', 'email'],
          created_at: '2026-12-14T08:00:00Z',
          updated_at: '2026-12-14T08:00:00Z',
        },
      ])
    }
    if (url.includes('/alerts/al-1/acknowledge') && method === 'POST') {
      spies?.ackAlert?.()
      return jsonResponse({ id: 'al-1', status: 'acknowledged' })
    }
    if (url.includes('/alerts/al-1/resolve') && method === 'POST') {
      spies?.resolveAlert?.()
      return jsonResponse({ id: 'al-1', status: 'resolved' })
    }
    if (url.includes('/alerts')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 1,
        limit: 100,
        offset: 0,
        alerts: [
          {
            id: 'al-1',
            organization_id: 'org-1',
            alert_rule_id: 'rule-1',
            monitoring_config_id: 'mon-1',
            detected_change_id: 'chg-1',
            research_execution_id: 'rex-1',
            alert_group_key: 'rule-1:mon-1:p-1:price_decreased',
            title: '[Price Drop >= 10%] Price Decreased',
            summary: 'Espresso Grinder Pro price decreased by 30.00%.',
            severity: 'high',
            status: 'open',
            suppressed_count: 2,
            triggered_at: '2026-12-14T10:00:10Z',
            acknowledged_by_id: null,
            acknowledged_at: null,
            resolved_by_id: null,
            resolved_at: null,
            resolution_note: null,
          },
        ],
      })
    }
    if (url.includes('/notifications/preferences') && method === 'PATCH') {
      const parsed = JSON.parse(String(init?.body ?? 'null'))
      expect(typeof parsed).toBe('object')
      expect(parsed).not.toBeNull()
      spies?.savePrefs?.()
      return jsonResponse({
        organization_id: 'org-1',
        user_id: 'user-1',
        in_app_enabled: true,
        email_enabled: false,
        min_severity: 'high',
        quiet_hours_start: '22:00',
        quiet_hours_end: '07:00',
        timezone: 'Asia/Kolkata',
        daily_digest_enabled: true,
        daily_digest_hour_utc: 8,
        immediate_high_priority: true,
        email_address_override: null,
        email_provider_configured: false,
        email_provider_name: 'unconfigured',
        last_digest_sent_at: null,
      })
    }
    if (url.includes('/notifications/preferences')) {
      return jsonResponse({
        organization_id: 'org-1',
        user_id: 'user-1',
        in_app_enabled: true,
        email_enabled: false,
        min_severity: 'low',
        quiet_hours_start: '22:00',
        quiet_hours_end: '07:00',
        timezone: 'UTC',
        daily_digest_enabled: false,
        daily_digest_hour_utc: 8,
        immediate_high_priority: true,
        email_address_override: null,
        email_provider_configured: false,
        email_provider_name: 'unconfigured',
        last_digest_sent_at: null,
      })
    }
    if (url.includes('/notifications')) {
      return jsonResponse({
        organization_id: 'org-1',
        total_count: 1,
        unread_count: 1,
        limit: 50,
        offset: 0,
        email_provider_configured: false,
        email_provider_name: 'unconfigured',
        notifications: [
          {
            id: 'notif-1',
            organization_id: 'org-1',
            user_id: 'user-1',
            alert_event_id: 'al-1',
            channel: 'in_app',
            recipient: 'user-1',
            title: '[Price Drop >= 10%] Price Decreased',
            message: 'Espresso Grinder Pro dropped 30%.',
            severity: 'high',
            is_read: false,
            read_at: null,
            delivery_status: 'delivered',
            attempt_count: 1,
            max_attempts: 3,
            next_retry_at: null,
            last_error: null,
            delivered_at: '2026-12-14T10:00:12Z',
            created_at: '2026-12-14T10:00:12Z',
          },
        ],
      })
    }
    if (url.includes('/sources')) {
      return jsonResponse([
        { id: 'src-1', source_key: 'merchant_product_feed', name: 'Merchant Feed', is_active: true },
      ])
    }
    return jsonResponse([])
  })
}

describe('Phase 5 Continuous Monitoring, Alerts & Notifications UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('renders Monitoring Center, creates a new configuration, and pauses monitor', async () => {
    const createMonitor = vi.fn()
    const pauseMonitor = vi.fn()
    vi.stubGlobal('fetch', buildMonitoringMockFetch({ createMonitor, pauseMonitor }))
    const user = userEvent.setup()

    renderWithAuth(<MonitoringCenterModule />, '/monitoring')

    await waitFor(() => {
      expect(screen.getByText('Daily Espresso Watch')).toBeInTheDocument()
      expect(screen.getByText('Latest Detected Changes')).toBeInTheDocument()
    })

    await user.click(screen.getByRole('button', { name: /New Monitor/i }))
    await user.type(screen.getByLabelText(/Monitor Name/i), 'New Price Watch')
    await user.click(screen.getByRole('button', { name: /Save Monitoring Config/i }))
    await waitFor(() => expect(createMonitor).toHaveBeenCalledTimes(1))

    await user.click(screen.getByRole('button', { name: /Pause Daily Espresso Watch/i }))
    await waitFor(() => expect(pauseMonitor).toHaveBeenCalledTimes(1))
  })

  it('renders Monitoring Detail execution timeline and checkpoints', async () => {
    vi.stubGlobal('fetch', buildMonitoringMockFetch())
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <AuthContext.Provider value={AUTH_VALUE}>
          <MemoryRouter initialEntries={['/monitoring/mon-1']}>
            <Routes>
              <Route path="/monitoring/:id" element={<MonitoringDetailModule />} />
            </Routes>
          </MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Daily Espresso Watch')).toBeInTheDocument()
      expect(screen.getByText(/Execution Timeline & Source Health/i)).toBeInTheDocument()
      expect(screen.getByText(/1 chg · 1 alert · 1 res/i)).toBeInTheDocument()
    })
  })

  it('renders Change Intelligence with FX provenance and date/category filters', async () => {
    vi.stubGlobal('fetch', buildMonitoringMockFetch())
    const user = userEvent.setup()
    renderWithAuth(<ChangeIntelligenceModule />, '/changes')

    await waitFor(() => {
      expect(
        screen.getByText(/Espresso Grinder Pro price decreased from 200.00 USD to 140.00 USD/i),
      ).toBeInTheDocument()
      expect(screen.getByText(/FX: Frankfurter API v2 \(Blended\)/i)).toBeInTheDocument()
    })

    await user.click(screen.getByRole('button', { name: /FX: Frankfurter API v2 \(Blended\)/i }))
    await waitFor(() => {
      expect(screen.getByText('Reference Exchange Rate')).toBeInTheDocument()
      expect(screen.getByText('Exchange Rate Date')).toBeInTheDocument()
      expect(screen.getByText('FX Data Source')).toBeInTheDocument()
    })
  })

  it('renders Alert Center and supports Acknowledge & Resolve triage', async () => {
    const ackAlert = vi.fn()
    const resolveAlert = vi.fn()
    vi.stubGlobal('fetch', buildMonitoringMockFetch({ ackAlert, resolveAlert }))
    const user = userEvent.setup()

    renderWithAuth(<AlertCenterModule />, '/alerts')

    await waitFor(() => {
      expect(screen.getByText('[Price Drop >= 10%] Price Decreased')).toBeInTheDocument()
      expect(screen.getByText(/2 duplicate\(s\) suppressed/i)).toBeInTheDocument()
      expect(screen.getByText('Spawned Research Run')).toBeInTheDocument()
    })

    await user.click(screen.getByRole('button', { name: /Acknowledge/i }))
    await waitFor(() => expect(ackAlert).toHaveBeenCalledTimes(1))

    await user.click(screen.getByRole('button', { name: /Resolve/i }))
    await waitFor(() => expect(resolveAlert).toHaveBeenCalledTimes(1))
  })

  it('renders Notification Settings honest Unavailable state and saves preferences', async () => {
    const savePrefs = vi.fn()
    vi.stubGlobal('fetch', buildMonitoringMockFetch({ savePrefs }))
    const user = userEvent.setup()

    renderWithAuth(<NotificationSettingsModule />, '/settings/notifications')

    await waitFor(() => {
      expect(screen.getByText('Unavailable')).toBeInTheDocument()
      expect(screen.getByText(/SMTP credentials are not configured/i)).toBeInTheDocument()
    })

    await user.clear(screen.getByLabelText(/Timezone/i))
    await user.type(screen.getByLabelText(/Timezone/i), 'Asia/Kolkata')
    await user.click(screen.getByRole('button', { name: /Save Preferences/i }))
    await waitFor(() => expect(savePrefs).toHaveBeenCalledTimes(1))
  })

  it('surfaces ErrorBanner cleanly when monitoring API fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ detail: 'Backend unavailable' }, 503)),
    )
    renderWithAuth(<MonitoringCenterModule />, '/monitoring')

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument()
    })
  })
})
