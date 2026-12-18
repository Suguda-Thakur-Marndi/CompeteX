export type ForecastEligibilityStatus =
  | 'ELIGIBLE'
  | 'LIMITED_HISTORY'
  | 'INSUFFICIENT_DATA'
  | 'STALE_DATA'
  | 'INVALID_HISTORY'
  | 'INSUFFICIENT_SEASONALITY'
  | 'MODEL_VALIDATION_FAILED'

export type ForecastConfidenceTier = 'HIGH' | 'MEDIUM' | 'LOW' | 'INSUFFICIENT'

export type ForecastRunStatus =
  | 'queued'
  | 'running'
  | 'completed'
  | 'insufficient_data'
  | 'failed'
  | 'cancelled'

export type ModelValidationStatus = 'VALIDATED' | 'NOT_VALIDATED' | 'OUTPERFORMED_BY_BASELINE'

export type AnomalyType =
  | 'PRICE_SPIKE'
  | 'PRICE_DROP'
  | 'UNUSUAL_DISCOUNT'
  | 'COMPETITOR_DIVERGENCE'
  | 'DATA_QUALITY_ANOMALY'

export type AnomalyStatus = 'open' | 'acknowledged' | 'resolved' | 'dismissed'

export interface EligibilityProduct {
  product_id: string
  product_title: string
  competitor_name: string | null
  country_code: string | null
  currency_code: string
  training_cutoff: string
  overall_status: ForecastEligibilityStatus
  reasons: string[]
  observation_count: number
  distinct_days: number
  span_days: number
  zero_or_invalid_count: number
  duplicate_timestamps_count: number
  missing_periods_count: number
  data_freshness: string
  eligible_models: string[]
  supported_horizons: number[]
  blocked_horizons: Record<string, string>
  model_eligibility: Record<string, string>
}

export interface EligibilitySummary {
  organization_id: string
  evaluated_at: string
  total_products: number
  status_counts: Record<string, number>
  items: EligibilityProduct[]
  methodology: string
}

export interface ForecastPrediction {
  id: string
  step_index: number
  target_date: string
  predicted_price: string
  lower_bound: string | null
  upper_bound: string | null
  currency_code: string
  is_baseline_reference: boolean
}

export interface HistoricalSeriesSnapshotPoint {
  obs_date: string
  price: string
  observation_count: number
  has_discount: boolean
  interpolated: boolean
}

export interface ForecastRun {
  id: string
  organization_id: string
  job_id: string | null
  product_id: string | null
  competitor_id: string | null
  market_id: string | null
  product_title_snapshot: string
  currency_code: string
  target_currency: string | null
  fx_fallback_policy: string
  fx_provenance_summary: Record<string, unknown>
  model_key: string
  model_version: string
  horizon_days: number
  window_days: number
  training_cutoff: string
  training_window_start: string | null
  training_window_end: string | null
  eligibility_status: ForecastEligibilityStatus | string
  eligibility_reasons: string[]
  confidence_tier: ForecastConfidenceTier | string
  confidence_factors: Record<string, unknown>
  data_freshness: string
  input_observation_count: number
  input_distinct_days: number
  input_span_days: string
  input_observation_ids: string[]
  historical_series_snapshot: HistoricalSeriesSnapshotPoint[]
  baseline_comparison: Record<string, unknown>
  status: ForecastRunStatus
  ai_used: boolean
  ai_provider: string | null
  ai_model: string | null
  narrative_summary: string
  methodology: string
  interval_methodology: string
  limitations: string[]
  disclaimer: string
  created_at: string
  predictions: ForecastPrediction[]
}

export interface ForecastModelSpec {
  id: string
  model_key: string
  model_version: string
  display_name: string
  category: string
  validation_status: ModelValidationStatus | string
  requires_min_observations: number
  requires_min_span_days: number
  supports_seasonality: boolean
  seasonal_period: number | null
  hyperparameters_json: Record<string, unknown>
  description: string
  limitations: string[]
}

export interface ForecastEvaluation {
  id: string
  organization_id: string
  product_id: string | null
  market_id: string | null
  forecast_run_id: string | null
  currency_code: string
  model_key: string
  model_version: string
  evaluation_methodology: string
  horizon_days: number
  training_window_start: string | null
  training_window_end: string | null
  test_window_start: string | null
  test_window_end: string | null
  observation_count: number
  fold_count: number
  mae: string | null
  rmse: string | null
  mape: string | null
  mape_note: string | null
  smape: string | null
  wape: string | null
  mean_bias: string | null
  pi_coverage: string | null
  baseline_model_key: string
  baseline_mae: string | null
  baseline_rmse: string | null
  beats_baseline: boolean | null
  validation_status: ModelValidationStatus | string
  details_json: Record<string, unknown>
  evaluated_at: string
}

export interface BacktestRunResult {
  organization_id: string
  product_id: string
  currency_code: string
  eligibility_status: ForecastEligibilityStatus
  recommended_model_key: string | null
  evaluations: ForecastEvaluation[]
  limitations: string[]
}

export interface MarketAnomaly {
  id: string
  organization_id: string
  product_id: string | null
  competitor_id: string | null
  market_id: string | null
  price_observation_id: string | null
  evidence_id: string | null
  alert_event_id: string | null
  anomaly_type: AnomalyType | string
  severity: string
  status: AnomalyStatus | string
  currency_code: string
  observed_price: string
  reference_mean: string | null
  reference_median: string | null
  z_score: string | null
  mad_score: string | null
  pct_change: string | null
  detection_method: string
  reference_window_days: number
  source_url: string | null
  summary: string
  explanation: string
  metadata_json: Record<string, unknown>
  observed_at: string
  detected_at: string
  reviewed_at: string | null
  resolution_note: string | null
}

export interface ForecastOverview {
  organization_id: string
  total_products: number
  eligible_products_count: number
  limited_history_count: number
  insufficient_data_count: number
  stale_or_invalid_count: number
  active_runs_count: number
  completed_runs_count: number
  validated_models_count: number
  open_anomalies_count: number
  disclaimer: string
  eligibility_distribution: Record<string, number>
  recent_runs: ForecastRun[]
  recent_anomalies: MarketAnomaly[]
  model_statuses: Array<{ model_key: string; validation_status: string }>
}

export interface PriceTrendItem {
  product_id: string
  product_title: string
  competitor_name: string | null
  country_code: string | null
  currency_code: string
  latest_price: string
  period_change_pct: number | null
  direction: string
  volatility_pct: number | null
  distinct_days: number
  observation_count: number
  eligibility_status: string
  data_freshness: string
}

export interface CompetitorTrendItem {
  competitor_name: string
  currency_code: string
  product_count: number
  observation_count: number
  distinct_days: number
  avg_price: number
  volatility_pct: number | null
  recent_change_pct: number | null
  trend_direction: string
  forecast_status: string
  limitations: string[]
}

export interface DiscountTrendItem {
  product_id: string
  product_title: string
  currency_code: string
  observation_count: number
  discounted_count: number
  discount_frequency_pct: number
  avg_discount_pct: number
  max_discount_pct: number
}

export interface DiscountTrendsResponse {
  total_observations: number
  discounted_observations: number
  discount_frequency_pct: number | null
  avg_discount_pct: number | null
  max_discount_pct: number | null
  items: DiscountTrendItem[]
  status: string
  limitations: string[]
}

export interface AvailabilityTrendItem {
  product_id: string
  product_title: string
  latest_availability: string | null
  observation_count: number
  distinct_days: number
  known_availability_count: number
  unavailable_rate_pct: number | null
  state_transitions: number
  freshness: string
  forecast_status: string
}

export interface AvailabilityTrendsResponse {
  forecast_status: string
  total_observations: number
  known_availability_count: number
  items: AvailabilityTrendItem[]
  limitations: string[]
}
