import { apiRequest } from './apiClient'

export interface SSOConfig {
  id: string
  organization_id: string
  provider_type: 'oidc' | 'oauth2' | 'saml'
  provider_preset: 'entra_id' | 'google_workspace' | 'okta' | 'custom'
  display_name: string
  issuer_url: string | null
  discovery_url: string | null
  authorization_endpoint: string | null
  token_endpoint: string | null
  jwks_uri: string | null
  client_id: string | null
  has_client_secret: boolean
  secret_hint: string | null
  scopes: string
  saml_entity_id: string | null
  saml_sso_url: string | null
  has_saml_certificate: boolean
  allowed_domains: string[]
  auto_provision_users: boolean
  default_role: 'viewer' | 'member' | 'admin'
  is_enabled: boolean
  is_enforced: boolean
  last_discovery_at: string | null
  last_error: string | null
  updated_at: string
}

export interface SecurityPolicy {
  organization_id: string
  enforce_sso: boolean
  allow_password_fallback: boolean
  require_mfa_claim: boolean
  session_ttl_minutes: number
  refresh_ttl_days: number
  max_concurrent_sessions: number
  require_approval_for_high_cost: boolean
  require_separation_of_duties: boolean
  allowed_ai_providers: string[]
  org_ai_provider: string | null
  has_org_ai_key: boolean
  org_ai_key_hint: string | null
  updated_at: string | null
}

export interface AuditEventItem {
  id: string
  organization_id: string | null
  actor_user_id: string | null
  event_type: string
  target_type: string | null
  target_id: string | null
  outcome: string
  details_json: Record<string, unknown>
  request_id: string | null
  created_at: string
}

export interface AuditEventPage {
  items: AuditEventItem[]
  total: number
  limit: number
  offset: number
}

export const enterpriseService = {
  getSsoConfig(orgId: string): Promise<SSOConfig | null> {
    return apiRequest<SSOConfig | null>(`/organizations/${orgId}/sso`)
  },
  updateSsoConfig(
    orgId: string,
    payload: Partial<SSOConfig> & { display_name: string; client_secret?: string },
  ): Promise<SSOConfig> {
    return apiRequest<SSOConfig>(`/organizations/${orgId}/sso`, {
      method: 'PUT',
      body: payload,
    })
  },
  discoverSso(orgId: string): Promise<SSOConfig> {
    return apiRequest<SSOConfig>(`/organizations/${orgId}/sso/discover`, {
      method: 'POST',
    })
  },
  getSecurityPolicy(orgId: string): Promise<SecurityPolicy> {
    return apiRequest<SecurityPolicy>(`/organizations/${orgId}/security-policy`)
  },
  updateSecurityPolicy(
    orgId: string,
    payload: Partial<SecurityPolicy> & { org_ai_api_key?: string },
  ): Promise<SecurityPolicy> {
    return apiRequest<SecurityPolicy>(`/organizations/${orgId}/security-policy`, {
      method: 'PUT',
      body: payload,
    })
  },
  listAuditEvents(orgId: string, limit = 25, offset = 0): Promise<AuditEventPage> {
    return apiRequest<AuditEventPage>(
      `/organizations/${orgId}/audit-events?limit=${limit}&offset=${offset}`,
    )
  },
}
