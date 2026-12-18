export type EvidenceClassification =
  | 'OBSERVED_FACT'
  | 'CALCULATED_RESULT'
  | 'ASSUMPTION'
  | 'AI_INTERPRETATION'

export type FindingCategory =
  | 'competitor'
  | 'product'
  | 'pricing'
  | 'customer'
  | 'market'
  | 'decision'

export type AutonomousProjectStatus = 'active' | 'archived'

export type PlanApprovalStatus = 'not_required' | 'pending' | 'approved' | 'rejected'

export type RecommendationApprovalStatus = 'not_required' | 'pending' | 'approved' | 'rejected'

export type AutonomousRecommendationPriority = 'low' | 'medium' | 'high' | 'critical'

export type ApprovalType =
  | 'budget_exceeded'
  | 'plan_scope'
  | 'scope_change'
  | 'consequential_action'
  | 'strategic_recommendation'

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'expired' | 'cancelled'

export type AutonomousExecutionStatus =
  | 'pending'
  | 'queued'
  | 'running'
  | 'paused'
  | 'awaiting_approval'
  | 'completed'
  | 'partially_completed'
  | 'failed'
  | 'cancelled'

export type ResearchDepth = 'quick' | 'standard' | 'deep'

export type QAStatus = 'verified' | 'needs_review' | 'rejected' | 'incomplete'

export interface BudgetLimitsInput {
  max_agent_executions?: number | null
  max_tool_calls?: number | null
  max_retries?: number | null
  max_duration_seconds?: number | null
  per_agent_timeout_seconds?: number | null
  max_concurrent_agents?: number | null
  max_evidence_records?: number | null
  max_tokens?: number | null
  max_cost_usd?: string | number | null
}

export interface AgentDescriptor {
  agent_key: string
  node_name: string
  display_name: string
  phase_role: string
  is_mandatory: boolean
  is_parallel_branch: boolean
}

export interface ServerBudgetBounds {
  hard_max_agent_executions: number
  hard_max_tool_calls: number
  hard_max_retries: number
  hard_max_duration_seconds: number
  hard_max_concurrent_agents: number
  hard_max_evidence_records: number
  hard_max_tokens: number
  depth_presets: Record<
    string,
    {
      max_agent_executions: number
      max_tool_calls: number
      max_retries: number
      max_duration_seconds: number
      per_agent_timeout_seconds: number
      max_concurrent_agents: number
      max_evidence_records: number
      max_tokens: number
    }
  >
}

export interface EvidenceCoverageStats {
  total_findings: number
  verified_findings: number
  needs_review_findings: number
  rejected_findings: number
  incomplete_findings: number
  total_evidence_links: number
  by_classification: Record<string, number>
}

export interface ConfidenceDistribution {
  high_count: number
  medium_count: number
  low_count: number
  average_confidence: string | null
}

export interface AutonomousProject {
  id: string
  organization_id: string
  legacy_project_id: string | null
  created_by_id: string | null
  name: string
  slug: string
  description: string | null
  status: AutonomousProjectStatus
  target_markets: string[]
  competitor_scope: string[]
  product_categories: string[]
  require_plan_approval: boolean
  require_action_approval: boolean
  default_budget_json: Record<string, unknown>
  archived_at: string | null
  created_at: string
  updated_at: string
}

export interface ResearchObjective {
  id: string
  organization_id: string
  autonomous_project_id: string
  created_by_id: string | null
  version: number
  title: string
  objective_text: string
  target_countries: string[]
  competitor_hints: string[]
  product_categories: string[]
  research_depth: ResearchDepth
  budget_limits_json: Record<string, unknown>
  evidence_requirements_json: Record<string, unknown>
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface ResearchExecutionPlan {
  id: string
  organization_id: string
  autonomous_project_id: string
  objective_id: string
  parent_plan_id: string | null
  version: number
  interpreted_objective: string
  selected_agents: string[]
  research_questions: string[]
  required_evidence_types: string[]
  selected_sources: string[]
  planned_tasks: Array<Record<string, unknown>>
  missing_information: string[]
  estimated_cost_usd: string | null
  estimated_duration_seconds: number | null
  requires_human_approval: boolean
  approval_status: PlanApprovalStatus
  plan_hash: string
  created_at: string
  updated_at: string
}

export interface AutonomousExecutionSummary {
  id: string
  organization_id: string
  autonomous_project_id: string | null
  objective_id: string | null
  execution_plan_id: string | null
  objective: string
  research_depth: ResearchDepth
  target_countries: string[]
  status: AutonomousExecutionStatus
  current_node: string | null
  progress_percent: number
  workflow_version: string
  selected_agents: string[]
  iterations_used: number
  collection_tasks_used: number
  retries_used: number
  total_tokens: number
  estimated_cost_usd: string | null
  max_duration_seconds: number
  max_iterations: number
  max_collection_tasks: number
  max_retries: number
  max_tokens: number
  max_cost_usd: string | null
  verified_observations_count: number
  paused_at: string | null
  pause_reason: string | null
  error_summary: string | null
  started_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  created_at: string
  updated_at: string
}

export interface AutonomousExecutionDetail extends AutonomousExecutionSummary {
  plan: ResearchExecutionPlan | null
  findings_count: number
  evidence_links_count: number
  recommendations_count: number
  pending_approvals_count: number
  report_id: string | null
}

export interface AutonomousProjectDetail extends AutonomousProject {
  active_objective: ResearchObjective | null
  objectives: ResearchObjective[]
  plans: ResearchExecutionPlan[]
  executions: AutonomousExecutionSummary[]
  pending_approvals_count: number
}

export interface AuditEvent {
  id: string
  organization_id: string
  execution_id: string
  agent_run_id: string | null
  agent_name: string
  event_type: string
  message: string
  details: Record<string, unknown> | null
  created_at: string
}

export interface AgentRunRecord {
  id: string
  execution_id: string
  agent_name: string
  node_name: string
  attempt_number: number
  status: string
  current_task: string | null
  progress_percent: number
  model_provider: string | null
  model_name: string | null
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  estimated_cost_usd: string | null
  duration_ms: number | null
  error_message: string | null
  output_summary: Record<string, unknown>
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export interface ExecutionTraceResponse {
  execution_id: string
  organization_id: string
  status: AutonomousExecutionStatus
  current_node: string | null
  progress_percent: number
  selected_agents: string[]
  agent_runs: AgentRunRecord[]
  audit_events: AuditEvent[]
}

export interface EvidenceLink {
  id: string
  organization_id: string
  execution_id: string
  finding_id: string | null
  recommendation_id: string | null
  source_id: string | null
  connector_key: string | null
  source_type: string
  source_url: string | null
  collection_job_id: string | null
  raw_evidence_id: string | null
  product_id: string | null
  competitor_id: string | null
  price_observation_id: string | null
  review_observation_id: string | null
  forecast_run_id: string | null
  simulation_run_id: string | null
  market_code: string | null
  currency_code: string | null
  evidence_excerpt: string | null
  collected_at: string
  observed_at: string | null
  lineage_metadata: Record<string, unknown>
  created_at: string
}

export interface ResearchFinding {
  id: string
  organization_id: string
  execution_id: string
  agent_name: string
  finding_category: FindingCategory
  classification: EvidenceClassification
  title: string
  claim_text: string
  structured_payload: Record<string, unknown>
  market_code: string | null
  currency_code: string | null
  confidence_score: string
  confidence_breakdown: Record<string, unknown>
  freshness_status: string
  qa_status: QAStatus
  qa_notes: string | null
  contradicts_finding_id: string | null
  dedup_fingerprint: string
  evidence_links: EvidenceLink[]
  created_at: string
  updated_at: string
}

export interface ResearchRecommendation {
  id: string
  organization_id: string
  execution_id: string
  simulation_run_id: string | null
  forecast_run_id: string | null
  title: string
  action_summary: string
  rationale: string
  priority: AutonomousRecommendationPriority
  expected_tradeoffs: unknown[]
  risks: unknown[]
  assumptions_json: Record<string, unknown>
  supporting_finding_ids: string[]
  confidence_score: string
  qa_status: string
  approval_status: RecommendationApprovalStatus
  applied_at: string | null
  applied_result_json: Record<string, unknown> | null
  evidence_links: EvidenceLink[]
  created_at: string
  updated_at: string
}

export interface ApprovalRecord {
  id: string
  organization_id: string
  autonomous_project_id: string
  execution_id: string | null
  approval_type: ApprovalType
  subject_type: string
  subject_id: string
  status: ApprovalStatus
  version: number
  requested_by_id: string | null
  decided_by_id: string | null
  summary: string
  details_json: Record<string, unknown>
  decision_reason: string | null
  decision_history: Array<{
    from_status: string | null
    to_status: string
    actor_id: string | null
    reason: string | null
    timestamp: string
    version: number
  }>
  expires_at: string
  decided_at: string | null
  created_at: string
  updated_at: string
}

export interface ApprovalHistoryResponse {
  approval_id: string
  organization_id: string
  execution_id: string | null
  approval_type: ApprovalType
  status: ApprovalStatus
  version: number
  decision_history: ApprovalRecord['decision_history']
  audit_events: AuditEvent[]
}

export interface ExecutionGovernanceStatus {
  execution_id: string
  organization_id: string
  autonomous_project_id: string | null
  execution_plan_id: string | null
  workflow_version: string
  status: AutonomousExecutionStatus
  current_node: string | null
  progress_percent: number
  paused_at: string | null
  pause_reason: string | null
  error_summary: string | null
  selected_agents: string[]
  has_checkpoint: boolean
  checkpoint_step: number | null
  completed_agents: string[]
  node_statuses: Record<string, string>
  pending_gate_node: string | null
  pending_approvals: ApprovalRecord[]
  latest_approval: ApprovalRecord | null
  can_pause: boolean
  can_resume: boolean
  can_cancel: boolean
  started_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  created_at: string
  updated_at: string
}

export interface AutonomousReport {
  id: string
  organization_id: string
  autonomous_project_id: string
  execution_id: string
  title: string
  executive_summary: string
  methodology: string
  fact_count: number
  calculated_count: number
  assumption_count: number
  interpretation_count: number
  sections_json: Record<string, unknown>
  limitations_json: string[]
  confidence_breakdown: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface AutonomousDashboardSummary {
  organization_id: string | null
  total_projects: number
  active_projects: number
  archived_projects: number
  active_executions: number
  paused_executions: number
  awaiting_approval_executions: number
  completed_executions: number
  partially_completed_executions: number
  failed_executions: number
  cancelled_executions: number
  pending_approvals: number
  evidence_coverage: EvidenceCoverageStats
  confidence_distribution: ConfidenceDistribution
  recent_executions: AutonomousExecutionSummary[]
  recent_activity: AuditEvent[]
  latest_recommendations: ResearchRecommendation[]
  agent_catalog: AgentDescriptor[]
  server_budget_limits: ServerBudgetBounds
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}
