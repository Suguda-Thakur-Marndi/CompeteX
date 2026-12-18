import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  autonomousResearchService,
  type CreateAutonomousProjectPayload,
  type StartAutonomousExecutionPayload,
  type UpdateAutonomousProjectPayload,
  type UpsertObjectivePayload,
} from '@/services/autonomousResearchService'
import type {
  ApprovalStatus,
  ApprovalType,
  AutonomousExecutionStatus,
  AutonomousProjectStatus,
  BudgetLimitsInput,
  EvidenceClassification,
  FindingCategory,
} from '@/types/autonomousResearch'

const ACTIVE_EXEC_STATUSES: Set<AutonomousExecutionStatus> = new Set([
  'pending',
  'queued',
  'running',
])

export function useAutonomousDashboard(organizationId?: string | null) {
  return useQuery({
    queryKey: ['autonomous-research', 'dashboard', organizationId ?? 'all'],
    queryFn: () => autonomousResearchService.getDashboard(organizationId ?? undefined),
    enabled: Boolean(organizationId),
  })
}

export function useAutonomousProjects(params: {
  organizationId?: string | null
  status?: AutonomousProjectStatus
  limit?: number
  offset?: number
}) {
  return useQuery({
    queryKey: ['autonomous-research', 'projects', params],
    queryFn: () =>
      autonomousResearchService.listProjects({
        organizationId: params.organizationId ?? undefined,
        status: params.status,
        limit: params.limit,
        offset: params.offset,
      }),
    enabled: Boolean(params.organizationId),
  })
}

export function useAutonomousProjectDetail(projectId?: string) {
  return useQuery({
    queryKey: ['autonomous-research', 'project', projectId],
    queryFn: () => autonomousResearchService.getProjectDetail(projectId as string),
    enabled: Boolean(projectId),
  })
}

export function useAutonomousExecutions(params: {
  organizationId?: string | null
  projectId?: string
  status?: string
  limit?: number
}) {
  return useQuery({
    queryKey: ['autonomous-research', 'executions', params],
    queryFn: () =>
      autonomousResearchService.listExecutions({
        organizationId: params.organizationId ?? undefined,
        projectId: params.projectId,
        status: params.status,
        limit: params.limit,
      }),
    enabled: Boolean(params.organizationId || params.projectId),
  })
}

export function useAutonomousExecutionDetail(executionId?: string) {
  return useQuery({
    queryKey: ['autonomous-research', 'execution', executionId],
    queryFn: () => autonomousResearchService.getExecutionDetail(executionId as string),
    enabled: Boolean(executionId),
    refetchInterval: (query) => {
      const st = query.state.data?.status
      return st && ACTIVE_EXEC_STATUSES.has(st) ? 3500 : false
    },
  })
}

export function useExecutionTrace(executionId?: string) {
  return useQuery({
    queryKey: ['autonomous-research', 'trace', executionId],
    queryFn: () => autonomousResearchService.getExecutionTrace(executionId as string),
    enabled: Boolean(executionId),
    refetchInterval: (query) => {
      const st = query.state.data?.status
      return st && ACTIVE_EXEC_STATUSES.has(st) ? 3500 : false
    },
  })
}

export function useExecutionGovernanceStatus(executionId?: string) {
  return useQuery({
    queryKey: ['autonomous-research', 'governance-status', executionId],
    queryFn: () => autonomousResearchService.getExecutionGovernanceStatus(executionId as string),
    enabled: Boolean(executionId),
    refetchInterval: (query) => {
      const st = query.state.data?.status
      return st && (ACTIVE_EXEC_STATUSES.has(st) || st === 'awaiting_approval') ? 4000 : false
    },
  })
}

export function useExecutionFindings(params: {
  executionId?: string
  classification?: EvidenceClassification
  category?: FindingCategory
  qa_status?: string
}) {
  return useQuery({
    queryKey: ['autonomous-research', 'findings', params],
    queryFn: () =>
      autonomousResearchService.listFindings({
        executionId: params.executionId as string,
        classification: params.classification,
        category: params.category,
        qa_status: params.qa_status,
      }),
    enabled: Boolean(params.executionId),
  })
}

export function useExecutionEvidence(params: { executionId?: string; source_type?: string }) {
  return useQuery({
    queryKey: ['autonomous-research', 'evidence', params],
    queryFn: () =>
      autonomousResearchService.listEvidence({
        executionId: params.executionId as string,
        source_type: params.source_type,
      }),
    enabled: Boolean(params.executionId),
  })
}

export function useExecutionRecommendations(executionId?: string) {
  return useQuery({
    queryKey: ['autonomous-research', 'execution-recommendations', executionId],
    queryFn: () => autonomousResearchService.listExecutionRecommendations(executionId as string),
    enabled: Boolean(executionId),
  })
}

export function useAutonomousReports(params: {
  organizationId?: string | null
  projectId?: string
  executionId?: string
}) {
  return useQuery({
    queryKey: ['autonomous-research', 'reports', params],
    queryFn: () =>
      autonomousResearchService.listReports({
        organizationId: params.organizationId ?? undefined,
        projectId: params.projectId,
        executionId: params.executionId,
      }),
    enabled: Boolean(params.organizationId || params.executionId || params.projectId),
  })
}

export function useAutonomousApprovals(params: {
  organizationId?: string | null
  projectId?: string
  executionId?: string
  approvalType?: ApprovalType
  status?: ApprovalStatus
}) {
  return useQuery({
    queryKey: ['autonomous-research', 'approvals', params],
    queryFn: () =>
      autonomousResearchService.listApprovals({
        organizationId: params.organizationId ?? undefined,
        projectId: params.projectId,
        executionId: params.executionId,
        approvalType: params.approvalType,
        status: params.status,
      }),
    enabled: Boolean(params.organizationId || params.executionId || params.projectId),
  })
}

export function useApprovalDetail(approvalId?: string) {
  return useQuery({
    queryKey: ['autonomous-research', 'approval', approvalId],
    queryFn: () => autonomousResearchService.getApproval(approvalId as string),
    enabled: Boolean(approvalId),
  })
}

export function useApprovalHistory(approvalId?: string) {
  return useQuery({
    queryKey: ['autonomous-research', 'approval-history', approvalId],
    queryFn: () => autonomousResearchService.getApprovalHistory(approvalId as string),
    enabled: Boolean(approvalId),
  })
}

export function useCreateAutonomousProject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: CreateAutonomousProjectPayload) =>
      autonomousResearchService.createProject(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useUpdateAutonomousProject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      projectId,
      payload,
    }: {
      projectId: string
      payload: UpdateAutonomousProjectPayload
    }) => autonomousResearchService.updateProject(projectId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useArchiveAutonomousProject() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (projectId: string) => autonomousResearchService.archiveProject(projectId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useUpsertObjective() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ projectId, payload }: { projectId: string; payload: UpsertObjectivePayload }) =>
      autonomousResearchService.upsertObjective(projectId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useGenerateExecutionPlan() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      projectId,
      payload,
    }: {
      projectId: string
      payload: {
        objective_id?: string
        requested_agents?: string[]
        target_urls?: string[]
        budget_limits?: BudgetLimitsInput
        require_plan_approval?: boolean
      }
    }) => autonomousResearchService.generatePlan(projectId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useApproveExecutionPlan() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ planId, reason }: { planId: string; reason?: string }) =>
      autonomousResearchService.approvePlan(planId, reason),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useStartAutonomousExecution() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      projectId,
      payload,
    }: {
      projectId: string
      payload: StartAutonomousExecutionPayload
    }) => autonomousResearchService.startExecution(projectId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useExecutionControlActions(executionId: string) {
  const qc = useQueryClient()
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
  }
  const pause = useMutation({
    mutationFn: (reason?: string) => autonomousResearchService.pauseExecution(executionId, reason),
    onSuccess: invalidate,
  })
  const resume = useMutation({
    mutationFn: (payload?: { approval_id?: string; reason?: string }) =>
      autonomousResearchService.resumeExecution(executionId, payload),
    onSuccess: invalidate,
  })
  const cancel = useMutation({
    mutationFn: (reason?: string) => autonomousResearchService.cancelExecution(executionId, reason),
    onSuccess: invalidate,
  })
  return { pause, resume, cancel }
}

export function useDecideRecommendation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({
      recommendationId,
      decision,
      reason,
    }: {
      recommendationId: string
      decision: 'approved' | 'rejected'
      reason?: string
    }) => autonomousResearchService.decideRecommendation(recommendationId, decision, reason),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useCreateAutonomousReport() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (executionId: string) => autonomousResearchService.createReport(executionId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
    },
  })
}

export function useApprovalDecisionActions() {
  const qc = useQueryClient()
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ['autonomous-research'] })
  }
  const decide = useMutation({
    mutationFn: (params: {
      approvalId: string
      decision: 'approved' | 'rejected'
      reason?: string
      expectedVersion?: number
      autoResume?: boolean
    }) => autonomousResearchService.decideApproval(params),
    onSuccess: invalidate,
  })
  const cancel = useMutation({
    mutationFn: (params: { approvalId: string; reason?: string; expectedVersion?: number }) =>
      autonomousResearchService.cancelApproval(params),
    onSuccess: invalidate,
  })
  return { decide, cancel }
}
