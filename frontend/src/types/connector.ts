export type ConnectorCategory =
  | 'product_catalog'
  | 'search_shopping'
  | 'merchant_feed'
  | 'review_intelligence'
  | 'currency_geo'

export type ConnectorLifecycleState =
  | 'NOT_CONFIGURED'
  | 'CONFIGURED'
  | 'AUTHENTICATION_REQUIRED'
  | 'PERMISSION_REQUIRED'
  | 'ACTIVE'
  | 'DEGRADED'
  | 'RATE_LIMITED'
  | 'DISABLED'
  | 'ERROR'

export type AvailabilityState =
  | 'AVAILABLE'
  | 'PARTIALLY_AVAILABLE'
  | 'INSUFFICIENT_DATA'
  | 'UNAVAILABLE'
  | 'STALE'
  | 'PERMISSION_REQUIRED'

export type MatchClassification =
  | 'EXACT_MATCH'
  | 'STRONG_MATCH'
  | 'POSSIBLE_MATCH'
  | 'UNVERIFIED'
  | 'REJECTED'

export interface ConnectorRegistryItem {
  connector_key: string
  provider_name: string
  name: string
  category: ConnectorCategory
  base_url: string
  documentation_url: string | null
  supported_countries: string[]
  supported_data_categories: string[]
  capabilities: Record<string, unknown>
  auth_requirements: string[]
  permission_requirements: string
  rate_limit_rpm: number
  freshness_sla_hours: number
  requires_target_url: boolean
  supports_reviews: boolean
  supports_individual_reviews: boolean
  license_notes: string
  version: string
  org_lifecycle_state: ConnectorLifecycleState
  configured_count: number
}

export interface SourcePolicy {
  id: string
  connector_key: string
  permission_granted: boolean
  permission_evidence_note: string | null
  allowed_domains: string[]
  allowed_countries: string[]
  allowed_categories: string[]
  license_type: string | null
  attribution_required: boolean
  retention_days: number
  respects_robots_txt: boolean
  proxy_allowed: boolean
  updated_at: string
}

export interface SourcePolicyInput {
  permission_granted: boolean
  permission_evidence_note?: string | null
  allowed_domains?: string[]
  allowed_countries?: string[]
  allowed_categories?: string[]
  license_type?: string | null
  attribution_required?: boolean
  retention_days?: number
  respects_robots_txt?: boolean
  proxy_allowed?: boolean
}

export interface ConnectorConfiguration {
  id: string
  organization_id: string
  connector_key: string
  research_source_id: string | null
  market_id: string | null
  name: string
  enabled: boolean
  lifecycle_state: ConnectorLifecycleState
  config_settings: Record<string, unknown>
  has_credentials: boolean
  credential_hint: string | null
  allowed_domains: string[]
  custom_rate_limit_rpm: number | null
  freshness_window_hours: number
  last_tested_at: string | null
  last_synced_at: string | null
  last_error: string | null
  policy: SourcePolicy | null
  created_at: string
  updated_at: string
}

export interface ConnectorHealthCheck {
  id: string
  configuration_id: string
  status: string
  healthy: boolean
  latency_ms: number | null
  http_status: number | null
  message: string
  details: Record<string, unknown>
  checked_at: string
}

export interface ConnectorSyncEvent {
  id: string
  stage: string
  level: string
  message: string
  details: Record<string, unknown>
  created_at: string
}

export interface ConnectorSyncRun {
  id: string
  organization_id: string
  configuration_id: string
  collection_job_id: string | null
  market_id: string | null
  connector_key: string
  trigger_type: string
  status: string
  idempotency_key: string | null
  target_url: string | null
  query: string | null
  freshness_skipped: boolean
  items_discovered: number
  items_normalized: number
  prices_recorded: number
  reviews_recorded: number
  matches_created: number
  errors_count: number
  error_summary: string | null
  provenance_summary: Record<string, unknown>
  started_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  created_at: string
  events: ConnectorSyncEvent[]
}

export interface MarketCoverageRow {
  market_id: string
  country_code: string
  country_name: string
  primary_currency: string
  supported_languages: string[]
  timezone: string | null
  availability_state: AvailabilityState
  product_count: number
  price_count: number
  competitor_count: number
  review_count: number
  enabled_connectors: string[]
  fresh_ratio: number
  last_observed_at: string | null
  explanations: string[]
}

export interface SourceCoverageRow {
  source_id: string
  source_key: string
  name: string
  source_type: string
  supported_countries: string[]
  availability_state: AvailabilityState
  product_count: number
  price_count: number
  review_count: number
  fresh_count: number
  stale_count: number
  last_collected_at: string | null
  explanations: string[]
}

export interface GlobalCoverageResponse {
  organization_id: string
  global_availability_state: AvailabilityState
  summary: {
    products_count: number
    competitors_count: number
    prices_count: number
    reviews_count: number
    duplicate_gtin_rate: number
    sync_failure_rate: number
    trust_score: number
    trust_components: Record<string, number>
    methodology: string
    freshness: Record<string, number>
    missing_fields_audit: Record<string, number>
    missing_data_explanations: string[]
  }
  markets: MarketCoverageRow[]
  sources: SourceCoverageRow[]
  categories: Array<{
    category: string
    product_count: number
    price_count: number
    review_count: number
    identifier_completeness: number
  }>
  products: Array<{
    product_id: string
    title: string
    source_key: string | null
    freshness: string
    has_price: boolean
    review_count: number
    missing_fields: string[]
  }>
  merchants: Array<{
    competitor_id: string
    name: string
    domain: string | null
    source_key: string | null
    product_count: number
  }>
}

export interface ProductSummaryBrief {
  id: string
  title: string
  brand: string | null
  gtin: string | null
  sku: string | null
  model_number: string | null
  source_id: string
  product_url: string
}

export interface ProductMatchReviewItem {
  id: string
  organization_id: string
  primary_product_id: string
  candidate_product_id: string
  classification: MatchClassification
  review_status: 'pending_review' | 'approved' | 'rejected'
  confidence_score: number
  matched_identifiers: string[]
  conflicts: string[]
  evidence_summary: Record<string, unknown>
  methodology: string
  reviewed_by_id: string | null
  reviewed_at: string | null
  review_note: string | null
  primary_product: ProductSummaryBrief | null
  candidate_product: ProductSummaryBrief | null
  created_at: string
  updated_at: string
}
