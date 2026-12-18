import { apiRequest } from './apiClient'
import type {
  ConnectorConfiguration,
  ConnectorHealthCheck,
  ConnectorRegistryItem,
  ConnectorSyncRun,
  GlobalCoverageResponse,
  MatchClassification,
  ProductMatchReviewItem,
  SourcePolicyInput,
} from '@/types/connector'

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '') continue
    search.set(k, String(v))
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export interface CreateConnectorConfigPayload {
  organizationId: string
  connectorKey: string
  name: string
  marketId?: string
  enabled?: boolean
  configSettings?: Record<string, unknown>
  credentials?: Record<string, string>
  allowedDomains?: string[]
  freshnessWindowHours?: number
  policy?: SourcePolicyInput
}

export interface UpdateConnectorConfigPayload {
  organizationId: string
  name?: string
  enabled?: boolean
  configSettings?: Record<string, unknown>
  credentials?: Record<string, string>
  clearCredentials?: boolean
  allowedDomains?: string[]
  freshnessWindowHours?: number
  policy?: SourcePolicyInput
}

export const connectorService = {
  listRegistry(organizationId?: string): Promise<ConnectorRegistryItem[]> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<ConnectorRegistryItem[]>(`/connectors/registry${qs}`)
  },

  getRegistryItem(connectorKey: string, organizationId?: string): Promise<ConnectorRegistryItem> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<ConnectorRegistryItem>(
      `/connectors/registry/${encodeURIComponent(connectorKey)}${qs}`,
    )
  },

  listConfigurations(organizationId?: string): Promise<ConnectorConfiguration[]> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<ConnectorConfiguration[]>(`/connectors/configurations${qs}`)
  },

  getConfiguration(configurationId: string, organizationId?: string): Promise<ConnectorConfiguration> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<ConnectorConfiguration>(`/connectors/configurations/${configurationId}${qs}`)
  },

  createConfiguration(payload: CreateConnectorConfigPayload): Promise<ConnectorConfiguration> {
    return apiRequest<ConnectorConfiguration>('/connectors/configurations', {
      method: 'POST',
      body: {
        organization_id: payload.organizationId,
        connector_key: payload.connectorKey,
        name: payload.name,
        market_id: payload.marketId || null,
        enabled: payload.enabled ?? true,
        config_settings: payload.configSettings ?? {},
        credentials: payload.credentials ?? {},
        allowed_domains: payload.allowedDomains ?? [],
        freshness_window_hours: payload.freshnessWindowHours ?? 24,
        policy: payload.policy ?? { permission_granted: false },
      },
    })
  },

  updateConfiguration(
    configurationId: string,
    payload: UpdateConnectorConfigPayload,
  ): Promise<ConnectorConfiguration> {
    return apiRequest<ConnectorConfiguration>(`/connectors/configurations/${configurationId}`, {
      method: 'PATCH',
      body: {
        organization_id: payload.organizationId,
        name: payload.name,
        enabled: payload.enabled,
        config_settings: payload.configSettings,
        credentials: payload.credentials,
        clear_credentials: payload.clearCredentials ?? false,
        allowed_domains: payload.allowedDomains,
        freshness_window_hours: payload.freshnessWindowHours,
        policy: payload.policy,
      },
    })
  },

  deleteConfiguration(configurationId: string, organizationId?: string): Promise<void> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<void>(`/connectors/configurations/${configurationId}${qs}`, {
      method: 'DELETE',
    })
  },

  testConnection(configurationId: string, organizationId?: string): Promise<ConnectorHealthCheck> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<ConnectorHealthCheck>(`/connectors/configurations/${configurationId}/test${qs}`, {
      method: 'POST',
    })
  },

  getHealthHistory(
    configurationId: string,
    organizationId?: string,
  ): Promise<ConnectorHealthCheck[]> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<ConnectorHealthCheck[]>(
      `/connectors/configurations/${configurationId}/health${qs}`,
    )
  },

  triggerSync(params: {
    configurationId: string
    organizationId: string
    countryCode?: string
    query?: string
    targetUrl?: string
    maxItems?: number
    forceRefresh?: boolean
  }): Promise<ConnectorSyncRun> {
    return apiRequest<ConnectorSyncRun>(
      `/connectors/configurations/${params.configurationId}/sync`,
      {
        method: 'POST',
        body: {
          organization_id: params.organizationId,
          country_code: params.countryCode || null,
          query: params.query || null,
          target_url: params.targetUrl || null,
          max_items: params.maxItems ?? 20,
          force_refresh: params.forceRefresh ?? false,
        },
      },
    )
  },

  listSyncRuns(params?: {
    organizationId?: string
    configurationId?: string
    limit?: number
  }): Promise<ConnectorSyncRun[]> {
    const qs = buildQuery({
      organization_id: params?.organizationId,
      configuration_id: params?.configurationId,
      limit: params?.limit,
    })
    return apiRequest<ConnectorSyncRun[]>(`/connectors/sync-runs${qs}`)
  },

  cancelSyncRun(runId: string, organizationId?: string): Promise<ConnectorSyncRun> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<ConnectorSyncRun>(`/connectors/sync-runs/${runId}/cancel${qs}`, {
      method: 'POST',
    })
  },

  getCoverage(organizationId?: string): Promise<GlobalCoverageResponse> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<GlobalCoverageResponse>(`/connectors/coverage${qs}`)
  },

  listProductMatches(params?: {
    organizationId?: string
    reviewStatus?: string
    limit?: number
  }): Promise<ProductMatchReviewItem[]> {
    const qs = buildQuery({
      organization_id: params?.organizationId,
      review_status: params?.reviewStatus,
      limit: params?.limit,
    })
    return apiRequest<ProductMatchReviewItem[]>(`/connectors/product-matches${qs}`)
  },

  evaluateProductMatches(organizationId: string, limit = 50): Promise<ProductMatchReviewItem[]> {
    return apiRequest<ProductMatchReviewItem[]>('/connectors/product-matches/evaluate', {
      method: 'POST',
      body: { organization_id: organizationId, limit },
    })
  },

  reviewProductMatch(params: {
    matchId: string
    organizationId: string
    reviewStatus: 'approved' | 'rejected' | 'pending_review'
    classification?: MatchClassification
    reviewNote?: string
  }): Promise<ProductMatchReviewItem> {
    return apiRequest<ProductMatchReviewItem>(
      `/connectors/product-matches/${params.matchId}/review`,
      {
        method: 'PATCH',
        body: {
          organization_id: params.organizationId,
          review_status: params.reviewStatus,
          classification: params.classification,
          review_note: params.reviewNote || null,
        },
      },
    )
  },
}
