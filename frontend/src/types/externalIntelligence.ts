export type ExternalProviderName = 'gemini' | 'tavily' | 'firecrawl' | 'serpapi' | 'newsapi'

export type ExternalProviderStatus =
  | 'available'
  | 'configured'
  | 'not_configured'
  | 'unauthorized'
  | 'rate_limited'
  | 'unavailable'
  | 'failed'

export interface ExternalProviderSnapshot {
  provider: ExternalProviderName
  configured: boolean
  status: ExternalProviderStatus
  message: string
  latency_ms: number | null
  checked_at: string
  last_error_code: string | null
  requests_total: number
  errors_total: number
  rate_limited_total: number
  avg_latency_ms: number
  details: Record<string, unknown>
}

export interface CitedStatement {
  claim: string
  classification: 'verified_fact' | 'estimate' | 'ai_interpretation' | string
  source_urls: string[]
}

export interface CompetitorProfileAnalysis {
  name: string
  summary: string
  strengths: string[]
  weaknesses: string[]
  product_features: string[]
  pricing_notes: string | null
  source_urls: string[]
}

export interface NewsSummaryItem {
  title: string
  url: string
  source_publisher: string | null
  published_at: string | null
  collected_at: string
  short_summary: string
}

export interface ExternalResearchAnalysis {
  insufficient_evidence?: boolean
  executive_summary?: string
  competitor_profiles?: CompetitorProfileAnalysis[]
  feature_comparison_notes?: CitedStatement[]
  swot?: {
    strengths?: CitedStatement[]
    weaknesses?: CitedStatement[]
    opportunities?: CitedStatement[]
    threats?: CitedStatement[]
  }
  market_positioning?: CitedStatement[]
  strategic_recommendations?: CitedStatement[]
  news_summaries?: NewsSummaryItem[]
  evidence_gaps?: string[]
  model_metadata?: Record<string, unknown>
}

export interface ExternalResearchSource {
  id: string
  provider_name: string
  source_type: string
  url: string
  title: string
  source_domain: string | null
  source_publisher: string | null
  competitor_name: string | null
  search_query: string | null
  rank_position: number | null
  snippet: string | null
  verification_status: string
  content_sha256: string | null
  published_at: string | null
  collected_at: string
  metadata: Record<string, unknown>
}

export interface ExternalResearchJobSummary {
  id: string
  organization_id: string
  company_name: string
  industry: string
  objective: string
  competitor_names: string[]
  competitor_urls: string[]
  status: 'queued' | 'running' | 'completed' | 'partial_success' | 'cancelled' | 'failed'
  current_stage: string
  progress_pct: number
  attempt_count: number
  provider_status: Record<
    string,
    { status?: string; records_collected?: number; message?: string; error_code?: string }
  >
  missing_providers: string[]
  warnings: string[]
  error_summary: string | null
  started_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  created_at: string
  updated_at: string
}

export interface ExternalResearchJobDetail extends ExternalResearchJobSummary {
  analysis: ExternalResearchAnalysis
  sources: ExternalResearchSource[]
}

export interface CreateExternalResearchPayload {
  organization_id: string
  company_name: string
  industry: string
  objective: string
  competitor_names: string[]
  competitor_urls: string[]
  options?: {
    use_tavily: boolean
    use_serpapi: boolean
    use_firecrawl: boolean
    use_newsapi: boolean
    use_gemini: boolean
  }
}
