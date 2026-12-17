import type { ConfidenceBreakdown, EvidenceItem } from '@/types/strategicIntelligence'

export type SimulationScenarioType =
  | 'pricing_adjustment'
  | 'discount_campaign'
  | 'competitor_price_change'
  | 'product_feature_change'
  | 'market_entry'
  | 'positioning_change'
  | 'custom_scenario'

export type SimulationScenarioStatus = 'draft' | 'active' | 'archived'
export type SimulationRunStatus = 'pending' | 'running' | 'completed' | 'failed'
export type AssumptionSourceType =
  | 'user_input'
  | 'observed_data'
  | 'phase4_analytics'
  | 'phase5_monitoring'
  | 'phase6_strategy'
  | 'fx_provider'

export type SimulationValueStatus = 'calculated' | 'assumption_based' | 'unavailable'

export interface SimulationAssumption {
  id?: string | null
  assumption_key: string
  assumption_value: string
  numeric_value?: string | null
  unit?: string | null
  currency?: string | null
  source_type: AssumptionSourceType
  source_reference?: string | null
  created_at?: string | null
  updated_at?: string | null
}

export interface SimulationScenario {
  id: string
  organization_id: string
  created_by: string | null
  name: string
  description: string | null
  scenario_type: SimulationScenarioType
  market_id: string | null
  product_id: string | null
  target_currency: string | null
  status: SimulationScenarioStatus
  config_payload: Record<string, unknown>
  assumptions: SimulationAssumption[]
  latest_run_id: string | null
  latest_run_status: SimulationRunStatus | null
  archived_at?: string | null
  created_at: string
  updated_at: string
}

export interface SimulationFxRecord {
  original_amount: string | null
  original_currency: string
  target_currency: string
  converted_amount: string | null
  exchange_rate: string | null
  observation_date: string | null
  rate_timestamp: string | null
  fx_source: string | null
  rate_type: string | null
  provider_key: string | null
  api_version: string | null
  conversion_status: 'native' | 'converted' | 'unavailable'
  fallback_applied: boolean
  fallback_policy: 'strict' | 'prior_available'
  fallback_reason: string | null
  unavailable_reason: string | null
  label: string | null
}

export interface SimulationBaselineSnapshot {
  product_id: string | null
  product_title: string | null
  competitor_id: string | null
  competitor_name: string | null
  market_id: string | null
  market_country_code: string | null
  market_currency_code: string | null
  observed_price: string | null
  observed_currency: string | null
  observed_price_target_currency: string | null
  target_currency: string | null
  observed_at: string | null
  data_freshness: string
  validated_peer_count: number
  peer_min_price: string | null
  peer_median_price: string | null
  peer_max_price: string | null
  peer_currency: string | null
  peer_products: Array<Record<string, unknown>>
  observed_features: Record<string, unknown>
  recent_changes_count: number
  match_confidence: number | null
  is_validated_match: boolean
  missing_fields: string[]
  limitations: string[]
  evidence_refs: EvidenceItem[]
}

export interface SimulationResultMetric {
  id: string | null
  metric_key: string
  metric_label: string
  category: string
  baseline_value: string | null
  simulated_value: string | null
  difference_value: string | null
  percentage_difference: string | null
  display_value: string | null
  value_status: SimulationValueStatus
  unit: string | null
  currency: string | null
  formula_id: string | null
  rounding_policy: string | null
  methodology: string
  confidence: number | null
  evidence_metadata: Record<string, unknown>
  calculated_at: string
}

export interface SimulationInterpretation {
  summary: string
  key_drivers: string[]
  tradeoffs: string[]
  evidence_gaps: string[]
  ai_used: boolean
  ai_provider: string | null
  ai_model: string | null
  fallback_note: string | null
  disclaimer: string
}

export interface SimulationRun {
  id: string
  organization_id: string
  scenario_id: string
  scenario_name: string | null
  scenario_type: SimulationScenarioType | null
  created_by: string | null
  calculation_version: string
  status: SimulationRunStatus
  baseline_snapshot: SimulationBaselineSnapshot
  assumptions_snapshot: SimulationAssumption[]
  results: SimulationResultMetric[]
  fx_provenance: SimulationFxRecord[]
  confidence_score: number | null
  confidence_tier: string | null
  confidence_breakdown: ConfidenceBreakdown | null
  warnings: string[]
  evidence_metadata: Record<string, unknown>
  ai_interpretation: SimulationInterpretation | null
  started_at: string | null
  completed_at: string | null
  error_details: string | null
  created_at: string
}

export type SensitivityParameterKey =
  | 'price_change_pct'
  | 'discount_percentage'
  | 'competitor_delta_pct'
  | 'fx_rate_shock_pct'
  | 'shipping_cost_delta'
  | 'unit_cost_delta'

export interface SensitivitySweepVariableInput {
  parameter_key: SensitivityParameterKey
  min_value: string
  max_value: string
  step: string
}

export interface SensitivityPoint {
  parameter_key: string
  parameter_value: string
  metric_key: string
  baseline_value: string | null
  simulated_value: string | null
  delta_value: string | null
  pct_delta: string | null
  currency: string | null
  unit: string | null
  value_status: SimulationValueStatus
}

export interface SensitivityDriverImpact {
  parameter_key: string
  min_outcome: string
  max_outcome: string
  impact_span: string
  unit: string | null
  currency: string | null
}

export interface SensitivityAnalysisResponse {
  simulation_run_id: string
  scenario_id: string
  target_metric_key: string
  currency: string | null
  methodology: string
  disclaimer: string
  points: SensitivityPoint[]
  ranked_drivers: SensitivityDriverImpact[]
  limitations: string[]
}

export interface SimulationComparisonRow {
  simulation_run_id: string
  scenario_id: string
  scenario_name: string
  scenario_type: string
  display_order: number
  market_country_code: string | null
  currency: string | null
  baseline_price: string | null
  simulated_primary_value: string | null
  primary_metric_key: string | null
  primary_delta: string | null
  primary_pct_delta: string | null
  confidence_score: number | null
  confidence_tier: string | null
  assumptions_count: number
  key_assumptions: string[]
  warnings: string[]
}

export interface SimulationComparison {
  id: string
  organization_id: string
  name: string
  description: string | null
  created_by: string | null
  target_currency: string | null
  rows: SimulationComparisonRow[]
  metric_matrix: Array<{
    metric_key: string
    metric_label: string
    unit: string | null
    currency: string | null
    values_by_run: Record<
      string,
      {
        baseline_value: string | null
        simulated_value: string | null
        difference_value: string | null
        percentage_difference: string | null
        display_value: string | null
        value_status: SimulationValueStatus
      }
    >
  }>
  comparability_warnings: string[]
  methodology: string
  created_at: string
}
