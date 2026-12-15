export type ResearchExecutionStatus =
  | 'pending'
  | 'queued'
  | 'running'
  | 'completed'
  | 'partially_completed'
  | 'failed'
  | 'cancelled'

export type ResearchDepth = 'quick' | 'standard' | 'deep'

export type AgentRunStatus =
  | 'pending'
  | 'running'
  | 'completed'
  | 'partially_completed'
  | 'failed'
  | 'skipped'
  | 'cancelled'

export type QAStatus = 'verified' | 'needs_review' | 'rejected' | 'incomplete'

export type MatchValidationStatus =
  | 'matched'
  | 'possible_match'
  | 'not_matched'
  | 'needs_review'
  | 'rejected'

export type InsightType =
  | 'pricing'
  | 'assortment'
  | 'sentiment'
  | 'positioning_gap'
  | 'quality_summary'
  | 'review_availability'

export interface AgentResearchCreatePayload {
  organization_id: string
  project_id?: string | null
  objective: string
  category?: string | null
  brand_or_product?: string | null
  target_countries: string[]
  research_depth: ResearchDepth
  target_urls?: string[]
  follow_up_interval_hours?: number | null
  idempotency_key?: string | null
}

export interface PlannedCollectionTask {
  source_key: string
  country_code: string
  collection_method: 'api' | 'http' | 'browser'
  query: string | null
  target_url: string | null
  max_items: number
  purpose: string
  rationale: string
}

export interface ResearchPlan {
  id: string
  execution_id: string
  product_category: string | null
  interpreted_objective: string
  target_countries: string[]
  research_depth: string
  required_data_types: string[]
  selected_sources: string[]
  planned_tasks: PlannedCollectionTask[]
  unsupported_requests: string[]
  estimated_tasks_count: number
  created_at: string
  updated_at: string
}

export interface AgentRun {
  id: string
  execution_id: string
  agent_name: string
  node_name: string
  attempt_number: number
  status: AgentRunStatus
  current_task: string | null
  progress_percent: number
  model_provider: string | null
  model_name: string | null
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  estimated_cost_usd: string | null
  duration_ms: number | null
  input_summary: Record<string, unknown>
  output_summary: Record<string, unknown>
  error_message: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export interface AgentExecutionEvent {
  id: string
  execution_id: string
  agent_run_id: string | null
  agent_name: string
  event_type: string
  message: string
  details: Record<string, unknown> | null
  created_at: string
}

export interface DiscoveredCompetitor {
  id: string
  execution_id: string
  competitor_id: string | null
  market_id: string | null
  name: string
  competitor_type: string
  domain: string | null
  website_url: string | null
  categories: string[]
  confidence_score: string
  qa_status: QAStatus
  discovery_rationale: string | null
  source_key: string | null
  source_url: string
  created_at: string
}

export interface ProductMatch {
  id: string
  execution_id: string
  primary_product_id: string
  matched_product_id: string
  primary_product_title: string | null
  matched_product_title: string | null
  match_confidence: string
  validation_status: MatchValidationStatus
  qa_status: QAStatus
  matched_identifiers: string[]
  differences: string[]
  matching_explanation: string
  created_at: string
}

export interface MarketInsight {
  id: string
  execution_id: string
  insight_type: InsightType
  title: string
  summary: string
  measured_facts: string[]
  interpretations: string[]
  confidence_score: string
  qa_status: QAStatus
  countries_covered: string[]
  supporting_product_ids: string[]
  supporting_price_ids: string[]
  created_at: string
}

export interface ResearchEvidenceReference {
  id: string
  execution_id: string
  collection_job_id: string | null
  raw_evidence_id: string | null
  product_id: string | null
  price_observation_id: string | null
  source_key: string | null
  source_url: string
  entity_type: string
  entity_id: string | null
  evidence_summary: string | null
  captured_at: string | null
  created_at: string
}

export interface PricingSummaryPayload {
  summary?: string
  regional_pricing_observations?: string[]
  price_change_notes?: string[]
  currency_notes?: string
  snapshots_count?: number
  anomalies_count?: number
  currencies_observed?: string[]
  snapshots?: Array<{
    price_observation_id?: string | null
    product_id: string
    product_title: string
    country_code: string | null
    currency_code: string
    latest_price: string
    original_price: string | null
    is_discounted: boolean
    min_price: string
    max_price: string
    observation_count: number
    availability: string | null
    shipping_info: string | null
    conversion_status: string
    source_url: string
    observed_at: string
  }>
  anomalies?: Array<{
    product_id: string
    product_title: string
    currency_code: string
    previous_price: string
    latest_price: string
    change_percent: number
    direction: 'increase' | 'decrease'
    observed_at: string
    source_url: string
    explanation: string
  }>
}

export interface ReviewSummaryPayload {
  availability_status: 'available' | 'unavailable' | 'partial'
  unavailable_reason: string | null
  authorized_sources_checked: string[]
  review_count: number
  average_rating: number | null
  sentiment_breakdown: Record<string, number>
  positive_themes: string[]
  negative_themes: string[]
  repeated_complaints: string[]
  feature_requests: string[]
  satisfaction_summary: string
  observations: Array<{
    product_id: string
    product_title: string
    source_key: string
    source_url: string
    rating_value: number | null
    rating_count: number | null
    review_text: string | null
    author: string | null
    published_at: string | null
    sentiment: string
  }>
  source_references: string[]
}

export interface ResearchExecution {
  id: string
  organization_id: string
  project_id: string | null
  created_by_id: string | null
  objective: string
  category: string | null
  brand_or_product: string | null
  target_countries: string[]
  research_depth: ResearchDepth
  target_urls: string[]
  status: ResearchExecutionStatus
  current_node: string | null
  progress_percent: number
  langgraph_thread_id: string
  model_provider: string | null
  model_name: string | null
  max_duration_seconds: number
  max_iterations: number
  max_collection_tasks: number
  max_retries: number
  max_tokens: number
  max_cost_usd: string | null
  iterations_used: number
  collection_tasks_used: number
  retries_used: number
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  estimated_cost_usd: string | null
  verified_observations_count: number
  review_availability_status: string
  error_summary: string | null
  idempotency_key: string | null
  follow_up_interval_hours: number | null
  next_scheduled_at: string | null
  started_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  created_at: string
  updated_at: string
}

export interface ResearchExecutionDetail extends ResearchExecution {
  review_summary_payload: ReviewSummaryPayload | null
  pricing_summary_payload: PricingSummaryPayload | null
  qa_summary_payload: {
    overall_status: QAStatus
    should_retry: boolean
    retry_reason: string | null
    verified_summary: string
    verified_count: number
    needs_review_count: number
    rejected_count: number
    incomplete_count: number
    issues: Array<{
      entity_type: string
      entity_ref: string
      severity: string
      issue_code: string
      message: string
      recommended_status: QAStatus
    }>
  } | null
  plan: ResearchPlan | null
  agent_runs: AgentRun[]
  events: AgentExecutionEvent[]
  discovered_competitors: DiscoveredCompetitor[]
  product_matches: ProductMatch[]
  insights: MarketInsight[]
  evidence_references: ResearchEvidenceReference[]
}

export interface AgentActivityResponse {
  execution_id: string
  status: ResearchExecutionStatus
  current_node: string | null
  progress_percent: number
  agent_runs: AgentRun[]
  events: AgentExecutionEvent[]
}
