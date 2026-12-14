export type CollectionJobStatus =
  | 'pending'
  | 'queued'
  | 'running'
  | 'completed'
  | 'partially_completed'
  | 'failed'
  | 'cancelled'

export type CollectionMethod = 'api' | 'http' | 'browser'
export type DataQualityStatus = 'valid' | 'partial' | 'invalid'

export interface ResearchSource {
  id: string
  source_key: string
  name: string
  source_type: string
  base_url: string
  supported_countries: string[]
  supported_methods: string[]
  requires_proxy: boolean
  is_active: boolean
  permissions_notes: string | null
  last_collected_at: string | null
  created_at: string
  updated_at: string
}

export interface CollectionJobCreatePayload {
  organization_id: string
  project_id?: string | null
  market_id?: string | null
  country_code?: string | null
  source_id?: string | null
  source_key?: string | null
  query?: string | null
  target_url?: string | null
  collection_method: CollectionMethod
  use_proxy?: boolean
  max_items?: number
  idempotency_key?: string | null
}

export interface CollectionErrorItem {
  id: string
  stage: string
  error_code: string
  message: string
  target_url: string | null
  retryable: boolean
  details: Record<string, unknown> | null
  occurred_at: string
}

export interface CollectionJob {
  id: string
  organization_id: string
  project_id: string | null
  market_id: string | null
  source_id: string
  source_key: string | null
  market_code: string | null
  idempotency_key: string | null
  query: string | null
  target_url: string | null
  collection_method: string
  use_proxy: boolean
  max_items: number
  status: CollectionJobStatus
  attempts: number
  max_attempts: number
  items_discovered: number
  items_extracted: number
  prices_recorded: number
  errors_count: number
  started_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  error_summary: string | null
  created_at: string
  updated_at: string
}

export interface CollectionJobDetail extends CollectionJob {
  errors: CollectionErrorItem[]
}

export interface ProductVariant {
  id: string
  sku: string | null
  gtin: string | null
  title: string
  attributes: Record<string, unknown>
  availability: string | null
  variant_url: string | null
}

export interface PriceObservation {
  id: string
  product_id: string
  variant_id: string | null
  market_id: string | null
  market_code: string | null
  source_id: string
  job_id: string | null
  price_amount: string
  original_price_amount: string | null
  currency_code: string
  normalized_currency_code: string | null
  normalized_price_amount: string | null
  exchange_rate_used: string | null
  exchange_rate_timestamp: string | null
  conversion_status: string
  is_discounted: boolean
  tax_included: boolean | null
  shipping_info: string | null
  availability: string | null
  data_quality_status: DataQualityStatus
  source_url: string
  observed_at: string
  created_at: string
}

export interface Product {
  id: string
  organization_id: string
  project_id: string | null
  competitor_id: string | null
  competitor_name: string | null
  market_id: string | null
  market_code: string | null
  source_id: string
  source_key: string | null
  external_id: string
  title: string
  brand: string | null
  description: string | null
  product_url: string
  image_urls: string[]
  category: string | null
  model_number: string | null
  sku: string | null
  gtin: string | null
  specifications: Record<string, unknown>
  availability: string | null
  data_quality_status: DataQualityStatus
  source_url: string
  collected_at: string
  created_at: string
  latest_price: PriceObservation | null
}

export interface ProductDetail extends Product {
  variants: ProductVariant[]
  raw_attributes: Record<string, unknown>
}

export interface ProxyHealthStatus {
  provider: string
  enabled: boolean
  configured: boolean
  protocol: string
  gateway_host: string
  rotating_port: number
  sticky_port_range: number[]
  allowed_countries: string[]
  timeout_seconds: number
  max_retries: number
  max_concurrency: number
  health_status: string
  probe_executed: boolean
  checked_at: string
  probe_result: {
    reachable: boolean
    country_code: string | null
    latency_ms: number | null
    status_code: number | null
    error: string | null
  } | null
  usage: {
    requests_total: number
    requests_succeeded: number
    requests_failed: number
    last_error: string | null
    last_checked_at: string | null
  }
}
