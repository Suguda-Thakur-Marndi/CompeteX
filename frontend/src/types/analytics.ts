export interface FxQuoteUsed {
  from_currency: string
  to_currency: string
  rate: string | null
  fx_source: string | null
  rate_timestamp: string | null
  observation_date?: string | null
  provider_key?: string | null
  rate_type?: string | null
  api_version?: string | null
  provider_attribution?: Array<{
    key: string
    date: string
    rate: string | null
    excluded?: boolean
  }> | null
  fallback_applied?: boolean
  fallback_reason?: string | null
  is_available: boolean
  unavailable_reason: string | null
}

export interface ProductPricingSummary {
  product_id: string
  product_title: string
  brand: string | null
  competitor_id: string | null
  competitor_name: string | null
  country_code: string | null
  currency_code: string
  match_group_key: string | null
  current_price: string
  lowest_price: string
  highest_price: string
  average_price: string
  median_price: string
  price_range: string
  original_price: string | null
  discount_percent: string | null
  price_change_amount: string | null
  price_change_percent: string | null
  is_zero_price: boolean
  observation_count: number
  availability: string | null
  latest_observed_at: string
  data_freshness: string
  target_currency: string | null
  converted_current_price: string | null
  converted_display_price?: string | null
  conversion_status: string
  fx_source: string | null
  exchange_rate_used: string | null
  exchange_rate_timestamp: string | null
  exchange_rate_date?: string | null
  fx_rate_type?: string | null
  fx_provider_key?: string | null
  fx_fallback_applied?: boolean
  fx_unavailable_reason?: string | null
  source_url: string
}

export interface CompetitorPriceDiff {
  match_group_key: string
  currency_code: string
  lowest_product_id: string
  lowest_product_title: string
  lowest_competitor: string | null
  lowest_price: string
  highest_product_id: string
  highest_product_title: string
  highest_competitor: string | null
  highest_price: string
  spread_amount: string
  spread_percent: string | null
  compared_count: number
}

export interface CountryPriceDiff {
  match_group_key: string
  currency_code: string
  countries: string[]
  lowest_country: string | null
  lowest_price: string
  highest_country: string | null
  highest_price: string
  spread_amount: string
  spread_percent: string | null
}

export interface PricingAnalyticsResponse {
  organization_id: string | null
  total_count: number
  limit: number
  offset: number
  target_currency: string | null
  zero_price_observations_count: number
  missing_price_products_count: number
  missing_price_products: Array<{
    product_id: string
    title: string
    brand: string | null
    country_code: string | null
  }>
  fx_quotes_used: FxQuoteUsed[]
  summaries: ProductPricingSummary[]
  competitor_differences: CompetitorPriceDiff[]
  country_differences: CountryPriceDiff[]
  methodology: string
}

export interface PricingHistoryPoint {
  price_observation_id: string
  product_id: string
  product_title: string
  competitor_name: string | null
  country_code: string | null
  currency_code: string
  price_amount: string
  original_price_amount: string | null
  is_discounted: boolean
  target_currency: string | null
  converted_price_amount: string | null
  converted_display_amount?: string | null
  conversion_status: string
  fx_source: string | null
  exchange_rate_used: string | null
  exchange_rate_timestamp: string | null
  exchange_rate_date?: string | null
  fx_rate_type?: string | null
  fx_provider_key?: string | null
  fx_fallback_applied?: boolean
  fx_unavailable_reason?: string | null
  observed_at: string
  source_url: string
}

export interface PricingIndexPoint {
  date: string
  currency_code: string
  index_value: string
  constituents_count: number
}

export interface PricingHistoryResponse {
  organization_id: string | null
  total_count: number
  limit: number
  offset: number
  target_currency: string | null
  fx_quotes_used?: FxQuoteUsed[]
  observations: PricingHistoryPoint[]
  pricing_index: PricingIndexPoint[]
  methodology: string
}

export interface CompetitorBenchmarkItem {
  competitor_id: string
  competitor_name: string
  domain: string | null
  website_url: string | null
  source_key: string | null
  catalog_breadth: number
  categories_count: number
  categories: string[]
  variants_count: number
  spec_completeness_ratio: string
  specification_keys: string[]
  currency_code: string | null
  avg_price: string | null
  min_price: string | null
  max_price: string | null
  price_position_rank: number | null
  price_position_label: string | null
  avg_rating: string | null
  rating_count: number
  availability_rate: string | null
  countries_covered: string[]
  historical_price_changes: number
  latest_observed_at: string | null
  data_freshness: string
  product_ids: string[]
}

export interface CompetitorBenchmarkResponse {
  organization_id: string | null
  total_count: number
  limit: number
  offset: number
  target_currency: string | null
  benchmarks: CompetitorBenchmarkItem[]
  methodology: string
  limitations: string[]
}

export interface ReviewTopicItem {
  topic_key: string
  topic_label: string
  mention_count: number
  positive_count: number
  neutral_count: number
  negative_count: number
  is_feature_request: boolean
  is_repeated_complaint: boolean
  avg_rating: number | null
  sample_excerpts: string[]
  source_urls: string[]
  product_ids: string[]
  competitor_ids: string[]
}

export interface ReviewAnalyticsResponse {
  organization_id: string | null
  availability_status: 'available' | 'partial' | 'unavailable'
  unavailable_reason: string | null
  authorized_sources_checked: string[]
  total_reviews: number
  average_rating: number | null
  rating_distribution: Record<string, number>
  sentiment_distribution: Record<string, number>
  topics: ReviewTopicItem[]
  repeated_complaints: ReviewTopicItem[]
  feature_requests: Array<{
    product_id: string
    product_title: string
    excerpt: string
    source_url: string
  }>
  sentiment_trends: Array<{
    date: string
    positive: number
    neutral: number
    negative: number
    total: number
  }>
  competitor_comparisons: Array<{
    competitor_id: string | null
    competitor_name: string
    review_count: number
    average_rating: number | null
    positive_count: number
    neutral_count: number
    negative_count: number
  }>
  observations: Array<{
    product_id: string
    product_title: string
    competitor_name: string
    country_code: string | null
    source_key: string
    source_url: string
    rating_value: number | null
    review_text: string | null
    author: string | null
    published_at: string | null
    sentiment: string
  }>
  limit: number
  offset: number
  methodology: string
  limitations: string[]
}

export interface ProductComparisonGroup {
  comparison_key: string
  comparison_basis: 'validated_match' | 'explicit_selection'
  title: string
  products: Array<{
    product_id: string
    title: string
    brand: string | null
    model_number: string | null
    sku: string | null
    gtin: string | null
    competitor_name: string | null
    country_code: string | null
    source_key: string | null
    source_url: string
    availability: string | null
    latest_price: {
      price_amount: string
      currency_code: string
      converted_price_amount: string | null
      target_currency: string | null
      fx_source: string | null
      observed_at: string
    } | null
    avg_rating: string | null
    rating_count: number | null
    warranty_info: string | null
    features: string[]
    variants: Array<{
      title: string
      sku: string | null
      gtin: string | null
      availability: string | null
      attributes: Record<string, unknown>
    }>
    specifications: Record<string, unknown>
  }>
  attribute_rows: Array<{
    attribute_key: string
    label: string
    status: string
    values_by_product: Record<string, unknown>
  }>
  shared_attributes: Record<string, unknown>
  differing_attributes: Record<string, unknown>
  missing_attributes_by_product: Record<string, string[]>
}

export interface ProductComparisonResponse {
  organization_id: string | null
  total_count: number
  limit: number
  offset: number
  comparisons: ProductComparisonGroup[]
  methodology: string
}

export interface MarketOpportunityItem {
  opportunity_type: string
  title: string
  description: string
  country_code: string | null
  confidence_score: number
  data_freshness: string
  supporting_observations: string[]
  competitor_references: Array<{ competitor_id?: string; competitor_name?: string }>
  product_references: Array<{ product_id?: string; title?: string }>
  evidence_urls: string[]
  limitations: string[]
  observed_at: string | null
}

export interface MarketOpportunitiesResponse {
  organization_id: string | null
  total_count: number
  limit: number
  offset: number
  opportunities: MarketOpportunityItem[]
  methodology: string
  limitations: string[]
}

export interface AnalyticsInsightItem {
  id: string
  source_layer: 'market_analysis_agent' | 'deterministic_analytics'
  execution_id: string | null
  insight_type: string
  title: string
  summary: string
  measured_facts: string[]
  interpretations: string[]
  supporting_evidence_refs: Array<{ product_id?: string; price_observation_id?: string; url?: string }>
  confidence_score: string
  quality_status: string
  data_limitations: string[]
  countries_covered: string[]
  generated_at: string | null
}

export interface AnalyticsInsightsResponse {
  organization_id: string | null
  total_count: number
  limit: number
  offset: number
  insights: AnalyticsInsightItem[]
}

export interface DataQualityResponse {
  organization_id: string | null
  overall_trust_score: string
  trust_tier: string
  latest_collected_at: string | null
  components: Record<string, string>
  observation_counts: Record<string, number>
  freshness_breakdown: Record<string, number>
  missing_information: Record<string, number>
  conflicting_sources: {
    conflicting_gtin_count?: number
    conflicting_gtins?: string[]
  }
  methodology: string
  limitations: string[]
}
