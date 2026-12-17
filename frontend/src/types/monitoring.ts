export type MonitoringFrequency = 'hourly' | 'every_6h' | 'every_12h' | 'daily' | 'weekly' | 'manual'
export type MonitoringTargetType =
  | 'competitor'
  | 'product'
  | 'product_match'
  | 'market'
  | 'source_catalog'
export type ChangeCategory = 'pricing' | 'availability' | 'product' | 'catalog' | 'data_quality'
export type AlertSeverity = 'informational' | 'low' | 'medium' | 'high' | 'critical'
export type AlertStatus = 'open' | 'acknowledged' | 'resolved'

export interface MonitoringConfig {
  id: string
  organization_id: string
  market_id: string | null
  created_by_id: string | null
  name: string
  target_type: MonitoringTargetType
  target_identifiers: string[]
  selected_sources: string[]
  frequency: MonitoringFrequency
  enabled: boolean
  status: string
  auto_research_enabled: boolean
  timeout_seconds: number
  max_retries: number
  next_run_at: string | null
  last_run_at: string | null
  last_success_at: string | null
  last_error_summary: string | null
  is_locked: boolean
  created_at: string
  updated_at: string
}

export interface MonitoringConfigCreate {
  organization_id: string
  market_id?: string | null
  name: string
  target_type: MonitoringTargetType
  target_identifiers: string[]
  selected_sources: string[]
  frequency: MonitoringFrequency
  enabled?: boolean
  auto_research_enabled?: boolean
}

export interface MonitoringExecution {
  id: string
  organization_id: string
  monitoring_config_id: string
  status: string
  trigger_mode: string
  attempts: number
  max_attempts: number
  collection_job_ids: string[]
  changes_detected_count: number
  alerts_generated_count: number
  research_triggered_count: number
  source_health: Record<string, string>
  error_summary: string | null
  started_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  created_at: string
}

export interface MonitoringCheckpoint {
  id: string
  monitoring_config_id: string
  target_key: string
  product_id: string | null
  last_price_amount: string | null
  last_currency_code: string | null
  last_availability: string | null
  last_title: string | null
  last_source_status: string
  last_observed_at: string | null
  source_url: string | null
  evidence_ref: string | null
  updated_at: string
}

export interface DetectedChange {
  id: string
  organization_id: string
  monitoring_config_id: string
  monitoring_execution_id: string | null
  target_id: string
  target_type: string
  product_id: string | null
  competitor_id: string | null
  market_id: string | null
  change_category: ChangeCategory | string
  change_type: string
  severity: AlertSeverity | string
  previous_value: Record<string, unknown> | null
  new_value: Record<string, unknown> | null
  absolute_diff: string | null
  percentage_diff: string | null
  currency_code: string | null
  fx_source: string | null
  exchange_rate_used: string | null
  exchange_rate_timestamp: string | null
  exchange_rate_date?: string | null
  fx_rate_type?: string | null
  fx_provider_key?: string | null
  source_url: string | null
  evidence_ref: string | null
  observation_timestamp: string | null
  detected_at: string
  confidence: string
  verification_status: string
  summary: string
  created_at: string
}

export interface DetectedChangeListResponse {
  organization_id: string | null
  total_count: number
  limit: number
  offset: number
  changes: DetectedChange[]
}

export interface MonitoringDetailResponse {
  configuration: MonitoringConfig
  recent_executions: MonitoringExecution[]
  checkpoints: MonitoringCheckpoint[]
  recent_changes: DetectedChange[]
}

export interface MonitoringHistoryResponse {
  monitoring_config_id: string
  executions: MonitoringExecution[]
  changes: DetectedChange[]
}

export interface AlertRule {
  id: string
  organization_id: string
  monitoring_config_id: string | null
  rule_name: string
  target_type: string | null
  target_id: string | null
  change_category: string
  change_type: string | null
  threshold_value: string | null
  comparison_method: string
  severity_override: string | null
  cooldown_minutes: number
  enabled: boolean
  auto_trigger_research: boolean
  notification_channels: string[]
  created_at: string
  updated_at: string
}

export interface AlertRuleCreate {
  organization_id: string
  monitoring_config_id?: string | null
  rule_name: string
  change_category: ChangeCategory
  change_type?: string | null
  threshold_value?: number | null
  comparison_method: string
  severity_override?: AlertSeverity | null
  cooldown_minutes?: number
  enabled?: boolean
  auto_trigger_research?: boolean
  notification_channels?: string[]
}

export interface AlertEvent {
  id: string
  organization_id: string
  alert_rule_id: string | null
  monitoring_config_id: string | null
  detected_change_id: string
  research_execution_id: string | null
  alert_group_key: string
  title: string
  summary: string
  severity: AlertSeverity | string
  status: AlertStatus | string
  suppressed_count: number
  triggered_at: string
  acknowledged_by_id: string | null
  acknowledged_at: string | null
  resolved_by_id: string | null
  resolved_at: string | null
  resolution_note: string | null
}

export interface AlertListResponse {
  organization_id: string | null
  total_count: number
  limit: number
  offset: number
  alerts: AlertEvent[]
}

export interface NotificationDelivery {
  id: string
  organization_id: string
  user_id: string | null
  alert_event_id: string | null
  channel: string
  recipient: string
  title: string
  message: string
  severity: string
  is_read: boolean
  read_at: string | null
  delivery_status: string
  attempt_count: number
  max_attempts: number
  next_retry_at: string | null
  last_error: string | null
  delivered_at: string | null
  created_at: string
}

export interface NotificationListResponse {
  organization_id: string | null
  total_count: number
  unread_count: number
  limit: number
  offset: number
  email_provider_configured: boolean
  email_provider_name: string
  notifications: NotificationDelivery[]
}

export interface NotificationPreference {
  organization_id: string
  user_id: string
  in_app_enabled: boolean
  email_enabled: boolean
  min_severity: AlertSeverity | string
  quiet_hours_start: string | null
  quiet_hours_end: string | null
  timezone: string
  daily_digest_enabled: boolean
  daily_digest_hour_utc: number
  immediate_high_priority: boolean
  email_address_override: string | null
  email_provider_configured: boolean
  email_provider_name: string
  last_digest_sent_at: string | null
}

export interface NotificationPreferenceUpdate {
  organization_id: string
  in_app_enabled?: boolean
  email_enabled?: boolean
  min_severity?: AlertSeverity
  quiet_hours_start?: string | null
  quiet_hours_end?: string | null
  timezone?: string
  daily_digest_enabled?: boolean
  daily_digest_hour_utc?: number
  immediate_high_priority?: boolean
  email_address_override?: string | null
}
