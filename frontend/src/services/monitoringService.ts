import { apiRequest } from './apiClient'
import type {
  AlertEvent,
  AlertListResponse,
  AlertRule,
  AlertRuleCreate,
  DetectedChange,
  DetectedChangeListResponse,
  MonitoringConfig,
  MonitoringConfigCreate,
  MonitoringDetailResponse,
  MonitoringExecution,
  MonitoringHistoryResponse,
  NotificationDelivery,
  NotificationListResponse,
  NotificationPreference,
  NotificationPreferenceUpdate,
} from '@/types/monitoring'

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '') continue
    search.set(k, String(v))
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export const monitoringService = {
  listConfigs(organizationId?: string, status?: string): Promise<MonitoringConfig[]> {
    const qs = buildQuery({ organization_id: organizationId, status })
    return apiRequest<MonitoringConfig[]>(`/monitoring${qs}`)
  },

  getDetail(monitoringId: string): Promise<MonitoringDetailResponse> {
    return apiRequest<MonitoringDetailResponse>(`/monitoring/${monitoringId}`)
  },

  getHistory(monitoringId: string, limit = 50): Promise<MonitoringHistoryResponse> {
    return apiRequest<MonitoringHistoryResponse>(`/monitoring/${monitoringId}/history?limit=${limit}`)
  },

  createConfig(payload: MonitoringConfigCreate): Promise<MonitoringConfig> {
    return apiRequest<MonitoringConfig>('/monitoring', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  updateConfig(
    monitoringId: string,
    payload: Partial<MonitoringConfigCreate> & { enabled?: boolean },
  ): Promise<MonitoringConfig> {
    return apiRequest<MonitoringConfig>(`/monitoring/${monitoringId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },

  deleteConfig(monitoringId: string): Promise<void> {
    return apiRequest<void>(`/monitoring/${monitoringId}`, { method: 'DELETE' })
  },

  runNow(monitoringId: string): Promise<MonitoringExecution> {
    return apiRequest<MonitoringExecution>(`/monitoring/${monitoringId}/run`, { method: 'POST' })
  },

  pauseConfig(monitoringId: string): Promise<MonitoringConfig> {
    return apiRequest<MonitoringConfig>(`/monitoring/${monitoringId}/pause`, { method: 'POST' })
  },

  resumeConfig(monitoringId: string): Promise<MonitoringConfig> {
    return apiRequest<MonitoringConfig>(`/monitoring/${monitoringId}/resume`, { method: 'POST' })
  },

  listChanges(params: {
    organizationId?: string
    monitoringConfigId?: string
    competitorId?: string
    productId?: string
    marketId?: string
    changeCategory?: string
    severity?: string
    dateFrom?: string
    dateTo?: string
    limit?: number
  }): Promise<DetectedChangeListResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      monitoring_config_id: params.monitoringConfigId,
      competitor_id: params.competitorId,
      product_id: params.productId,
      market_id: params.marketId,
      change_category: params.changeCategory,
      severity: params.severity,
      date_from: params.dateFrom,
      date_to: params.dateTo,
      limit: params.limit,
    })
    return apiRequest<DetectedChangeListResponse>(`/changes${qs}`)
  },

  getChange(changeId: string): Promise<DetectedChange> {
    return apiRequest<DetectedChange>(`/changes/${changeId}`)
  },

  listAlerts(params: {
    organizationId?: string
    status?: string
    severity?: string
    limit?: number
  }): Promise<AlertListResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      status: params.status,
      severity: params.severity,
      limit: params.limit,
    })
    return apiRequest<AlertListResponse>(`/alerts${qs}`)
  },

  acknowledgeAlert(alertId: string): Promise<AlertEvent> {
    return apiRequest<AlertEvent>(`/alerts/${alertId}/acknowledge`, { method: 'POST' })
  },

  resolveAlert(alertId: string, resolutionNote?: string): Promise<AlertEvent> {
    return apiRequest<AlertEvent>(`/alerts/${alertId}/resolve`, {
      method: 'POST',
      body: JSON.stringify({ resolution_note: resolutionNote || null }),
    })
  },

  listAlertRules(organizationId?: string): Promise<AlertRule[]> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<AlertRule[]>(`/alerts/rules${qs}`)
  },

  createAlertRule(payload: AlertRuleCreate): Promise<AlertRule> {
    return apiRequest<AlertRule>('/alerts/rules', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  deleteAlertRule(ruleId: string): Promise<void> {
    return apiRequest<void>(`/alerts/rules/${ruleId}`, { method: 'DELETE' })
  },

  listNotifications(params: {
    organizationId?: string
    unreadOnly?: boolean
    limit?: number
  }): Promise<NotificationListResponse> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      unread_only: params.unreadOnly,
      limit: params.limit,
    })
    return apiRequest<NotificationListResponse>(`/notifications${qs}`)
  },

  getNotificationPreferences(organizationId?: string): Promise<NotificationPreference> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<NotificationPreference>(`/notifications/preferences${qs}`)
  },

  updateNotificationPreferences(
    payload: NotificationPreferenceUpdate,
  ): Promise<NotificationPreference> {
    return apiRequest<NotificationPreference>('/notifications/preferences', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },

  markNotificationRead(notificationId: string): Promise<NotificationDelivery> {
    return apiRequest<NotificationDelivery>(`/notifications/${notificationId}/read`, {
      method: 'POST',
    })
  },

  markAllNotificationsRead(organizationId?: string): Promise<{ marked_read_count: number }> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest<{ marked_read_count: number }>(`/notifications/read-all${qs}`, {
      method: 'POST',
    })
  },
}
