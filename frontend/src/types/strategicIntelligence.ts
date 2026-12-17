export type ConfidenceTier = 'high' | 'medium' | 'low' | 'insufficient'

export type StrategyPosture =
  | 'maintain_current_pricing'
  | 'consider_price_reduction'
  | 'consider_price_increase'
  | 'introduce_promotional_campaign'
  | 'review_regional_pricing'
  | 'investigate_high_competitor_price'
  | 'investigate_large_discount'

export type FeaturePresenceState = 'present' | 'explicitly_absent' | 'unknown_not_observed'

export type RecommendationCategory =
  | 'pricing'
  | 'product_positioning'
  | 'competitor_response'
  | 'customer_experience'
  | 'market_gap'
  | 'data_coverage'

export type RecommendationPriority = 'critical' | 'high' | 'medium' | 'low'
export type RecommendationStatus = 'open' | 'reviewed' | 'accepted' | 'dismissed'

export interface EvidenceItem {
  entity_type: string
  entity_id: string
  label: string
  source_url: string | null
  source_key: string | null
  observed_at: string | null
  confidence: number | null
}

export interface ConfidenceBreakdown {
  score: number
  tier: ConfidenceTier
  sample_size_factor: number
  match_factor: number
  freshness_factor: number
  source_diversity_factor: number
  consistency_factor: number
  limiting_factors: string[]
}

export interface CompetitorIndicatorItem {
  dimension: string
  claim: string
  measured_value: string
  comparison_context: string
  evidence: EvidenceItem[]
  caveat: string | null
}

export interface UnobservedIndicatorItem {
  dimension: string
  reason: string
  note: string
}

export interface CompetitorStrategyProfile {
  competitor_id: string
  competitor_name: string
  domain: string | null
  website_url: string | null
  source_key: string | null
  country_code: string | null
  target_currency: string | null
  strengths: CompetitorIndicatorItem[]
  weaknesses: CompetitorIndicatorItem[]
  unobserved_indicators: UnobservedIndicatorItem[]
  metrics_summary: Record<string, unknown>
  recent_change_count: number
  confidence: ConfidenceBreakdown
  evidence_refs: EvidenceItem[]
  limitations: string[]
  methodology: string
  latest_observed_at: string | null
}

export interface PricingStrategyItem {
  product_id: string
  product_title: string
  competitor_id: string | null
  competitor_name: string | null
  market_country_code: string | null
  match_group_key: string | null
  strategy_type: StrategyPosture
  current_observed_price: string
  comparison_min_price: string | null
  comparison_median_price: string | null
  comparison_max_price: string | null
  peer_count: number
  currency_code: string
  original_observed_price?: string | null
  original_currency_code?: string | null
  fx_source: string | null
  exchange_rate_used: string | null
  exchange_rate_timestamp: string | null
  exchange_rate_date?: string | null
  fx_rate_type?: string | null
  fx_provider_key?: string | null
  fx_conversion_methodology?: string | null
  suggested_price_low: string | null
  suggested_price_high: string | null
  target_omitted_reason: string | null
  volatility_cv_percent: string | null
  volatility_status: string
  price_trend_percent: string | null
  trend_direction: string
  discount_frequency_ratio: string | null
  latest_discount_percent: string | null
  regional_spread_percent: string | null
  historical_window_days: number
  rationale: string
  confidence: ConfidenceBreakdown
  evidence_refs: EvidenceItem[]
  limitations: string[]
  methodology: string
  observed_at: string | null
}

export interface TriStateCell {
  state: FeaturePresenceState
  display_value: string | null
  source_note: string | null
}

export interface FeatureMatrixRow {
  attribute_key: string
  label: string
  category: string
  cells_by_product: Record<string, TriStateCell>
  gap_classification:
    | 'shared_present'
    | 'differentiated'
    | 'explicit_gap'
    | 'partial_unknown'
    | 'all_unknown'
}

export interface ProductPositioningAnalysis {
  comparison_key: string
  title: string
  equivalence_confidence: number
  is_validated_match: boolean
  equivalence_note: string
  products: Array<{
    product_id: string
    title: string
    brand: string | null
    competitor_name: string | null
    availability: string | null
    source_url: string
  }>
  feature_matrix: FeatureMatrixRow[]
  shared_features: string[]
  unique_features_by_product: Record<string, string[]>
  explicit_gaps_by_product: Record<string, string[]>
  unverified_attributes_by_product: Record<string, string[]>
  positioning_recommendations: Array<{
    recommendation_type: string
    target_product_id: string
    target_product_title: string
    attribute_label: string
    rationale: string
    confidence: number
  }>
  confidence: ConfidenceBreakdown
  evidence_refs: EvidenceItem[]
  limitations: string[]
  methodology: string
}

export interface CustomerNeedItem {
  need_type: 'recurring_complaint' | 'positive_experience' | 'feature_request' | 'unmet_need'
  category: string
  label: string
  mention_count: number
  complaint_count: number
  positive_count: number
  feature_request_count: number
  affected_products: Array<{ product_id: string; title: string }>
  sources: string[]
  review_date_range: { earliest?: string | null; latest?: string | null }
  sanitized_excerpts: string[]
  evidence: EvidenceItem[]
  confidence: ConfidenceBreakdown
  sample_size_limitation: string
}

export interface CustomerNeedsReport {
  organization_id: string | null
  availability_status: 'available' | 'partial' | 'insufficient_data' | 'unavailable'
  unavailable_reason: string | null
  minimum_sample_threshold: number
  total_verified_reviews: number
  text_reviews_count: number
  summary_source: 'deterministic' | 'ai_grounded_summary'
  narrative_summary: string | null
  needs: CustomerNeedItem[]
  recurring_complaints: CustomerNeedItem[]
  positive_experiences: CustomerNeedItem[]
  feature_requests: CustomerNeedItem[]
  unmet_needs: CustomerNeedItem[]
  authorized_sources_checked: string[]
  sample_size_limitation: string
  methodology: string
  limitations: string[]
}

export interface StrategicRecommendation {
  id: string | null
  recommendation_key: string
  category: RecommendationCategory
  action_type: string
  priority: RecommendationPriority
  priority_score: number
  status: RecommendationStatus
  title: string
  summary: string
  measured_facts: string[]
  ai_rationale: string | null
  country_code: string | null
  competitor_id: string | null
  product_id: string | null
  confidence: ConfidenceBreakdown
  evidence_refs: EvidenceItem[]
  limitations: string[]
  methodology: string
  reviewed_at: string | null
  review_note: string | null
}

export interface StrategicOverviewResponse {
  analysis_run_id: string | null
  organization_id: string | null
  country_code: string | null
  target_currency: string | null
  window_days: number
  generated_at: string
  executive_summary: string
  ai_used: boolean
  ai_provider: string | null
  ai_model: string | null
  overall_confidence: ConfidenceBreakdown
  counts: {
    competitors_analyzed: number
    pricing_strategies: number
    positioning_matrices: number
    market_opportunities: number
    recommendations: number
    high_or_critical_recommendations: number
  }
  top_recommendations: StrategicRecommendation[]
  market_opportunities: Array<{
    opportunity_key: string
    opportunity_type: string
    title: string
    description: string
    country_code: string | null
    freshness: string
    signal_sources: string[]
    confidence: ConfidenceBreakdown
    limitations: string[]
  }>
  customer_needs_status: string
  data_quality: Record<string, unknown>
  limitations: string[]
  methodology: string
}

export interface ExecutiveReport {
  id: string
  organization_id: string
  analysis_run_id: string | null
  title: string
  report_type: string
  country_code: string | null
  target_currency: string | null
  window_days: number
  executive_summary: string
  ai_enhanced: boolean
  ai_provider: string | null
  ai_model: string | null
  overall_confidence: number
  sections: Record<string, unknown>
  markdown_content: string
  evidence_refs: EvidenceItem[]
  limitations: string[]
  methodology: string
  generated_at: string
}
