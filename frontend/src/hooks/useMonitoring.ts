import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { monitoringService } from '@/services/monitoringService'
import type {
  AlertRuleCreate,
  MonitoringConfigCreate,
  NotificationPreferenceUpdate,
} from '@/types/monitoring'

export function useMonitoringConfigs(organizationId?: string, status?: string) {
  return useQuery({
    queryKey: ['monitoring', 'configs', organizationId ?? 'default', status ?? 'all'],
    queryFn: () => monitoringService.listConfigs(organizationId, status),
  })
}

export function useMonitoringDetail(monitoringId?: string) {
  return useQuery({
    queryKey: ['monitoring', 'detail', monitoringId ?? 'none'],
    queryFn: () => monitoringService.getDetail(monitoringId!),
    enabled: Boolean(monitoringId),
  })
}

export function useDetectedChanges(params: {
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
}) {
  return useQuery({
    queryKey: ['monitoring', 'changes', params],
    queryFn: () => monitoringService.listChanges(params),
  })
}

export function useAlerts(params: {
  organizationId?: string
  status?: string
  severity?: string
  limit?: number
}) {
  return useQuery({
    queryKey: ['monitoring', 'alerts', params],
    queryFn: () => monitoringService.listAlerts(params),
  })
}

export function useAlertRules(organizationId?: string) {
  return useQuery({
    queryKey: ['monitoring', 'alert-rules', organizationId ?? 'default'],
    queryFn: () => monitoringService.listAlertRules(organizationId),
  })
}

export function useNotifications(params: {
  organizationId?: string
  unreadOnly?: boolean
  limit?: number
}) {
  return useQuery({
    queryKey: ['monitoring', 'notifications', params],
    queryFn: () => monitoringService.listNotifications(params),
  })
}

export function useNotificationPreferences(organizationId?: string) {
  return useQuery({
    queryKey: ['monitoring', 'notification-preferences', organizationId ?? 'default'],
    queryFn: () => monitoringService.getNotificationPreferences(organizationId),
  })
}

export function useCreateMonitoringConfig() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: MonitoringConfigCreate) => monitoringService.createConfig(payload),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['monitoring'] }),
  })
}

export function useMonitoringActions() {
  const qc = useQueryClient()
  const invalidate = () => void qc.invalidateQueries({ queryKey: ['monitoring'] })

  return {
    runNow: useMutation({
      mutationFn: (id: string) => monitoringService.runNow(id),
      onSuccess: invalidate,
    }),
    pause: useMutation({
      mutationFn: (id: string) => monitoringService.pauseConfig(id),
      onSuccess: invalidate,
    }),
    resume: useMutation({
      mutationFn: (id: string) => monitoringService.resumeConfig(id),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: string) => monitoringService.deleteConfig(id),
      onSuccess: invalidate,
    }),
  }
}

export function useAlertActions() {
  const qc = useQueryClient()
  const invalidate = () => void qc.invalidateQueries({ queryKey: ['monitoring'] })

  return {
    acknowledge: useMutation({
      mutationFn: (id: string) => monitoringService.acknowledgeAlert(id),
      onSuccess: invalidate,
    }),
    resolve: useMutation({
      mutationFn: ({ id, note }: { id: string; note?: string }) =>
        monitoringService.resolveAlert(id, note),
      onSuccess: invalidate,
    }),
    createRule: useMutation({
      mutationFn: (payload: AlertRuleCreate) => monitoringService.createAlertRule(payload),
      onSuccess: invalidate,
    }),
    deleteRule: useMutation({
      mutationFn: (id: string) => monitoringService.deleteAlertRule(id),
      onSuccess: invalidate,
    }),
  }
}

export function useNotificationActions() {
  const qc = useQueryClient()
  const invalidate = () => void qc.invalidateQueries({ queryKey: ['monitoring'] })

  return {
    updatePrefs: useMutation({
      mutationFn: (payload: NotificationPreferenceUpdate) =>
        monitoringService.updateNotificationPreferences(payload),
      onSuccess: invalidate,
    }),
    markRead: useMutation({
      mutationFn: (id: string) => monitoringService.markNotificationRead(id),
      onSuccess: invalidate,
    }),
    markAllRead: useMutation({
      mutationFn: (orgId?: string) => monitoringService.markAllNotificationsRead(orgId),
      onSuccess: invalidate,
    }),
  }
}
