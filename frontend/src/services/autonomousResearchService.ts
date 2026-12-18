import { ApiClientError, apiRequest, authStorage } from './apiClient'
import type {
  ApprovalHistoryResponse,
  ApprovalRecord,
  ApprovalStatus,
  ApprovalType,
  AutonomousDashboardSummary,
  AutonomousExecutionDetail,
  AutonomousExecutionSummary,
  AutonomousProject,
  AutonomousProjectDetail,
  AutonomousProjectStatus,
  AutonomousReport,
  BudgetLimitsInput,
  EvidenceClassification,
  EvidenceLink,
  ExecutionGovernanceStatus,
  ExecutionTraceResponse,
  FindingCategory,
  PaginatedResponse,
  ResearchDepth,
  ResearchExecutionPlan,
  ResearchFinding,
  ResearchObjective,
  ResearchRecommendation,
} from '@/types/autonomousResearch'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, '') || 'http://localhost:8000/api/v1'

function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue
    search.set(k, String(v))
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export interface CreateAutonomousProjectPayload {
  organization_id: string
  name: string
  slug?: string
  description?: string
  target_markets: string[]
  competitor_scope?: string[]
  product_categories?: string[]
  require_plan_approval: boolean
  require_action_approval: boolean
  require_separation_of_duties?: boolean
  objective_title: string
  objective_text: string
  research_depth: ResearchDepth
  requested_agents?: string[]
  budget_limits?: BudgetLimitsInput
}

export interface UpdateAutonomousProjectPayload {
  name?: string
  description?: string
  target_markets?: string[]
  competitor_scope?: string[]
  product_categories?: string[]
  require_plan_approval?: boolean
  require_action_approval?: boolean
  require_separation_of_duties?: boolean
  requested_agents?: string[]
  budget_limits?: BudgetLimitsInput
}

export interface UpsertObjectivePayload {
  title: string
  objective_text: string
  target_countries: string[]
  competitor_hints?: string[]
  product_categories?: string[]
  research_depth: ResearchDepth
  requested_agents?: string[]
  budget_limits?: BudgetLimitsInput
}

export interface StartAutonomousExecutionPayload {
  objective_id?: string
  execution_plan_id?: string
  category?: string
  brand_or_product?: string
  target_countries?: string[]
  target_urls?: string[]
  research_depth?: ResearchDepth
  requested_agents?: string[]
  budget_limits?: BudgetLimitsInput
  idempotency_key?: string
  require_plan_approval?: boolean
  require_action_approval?: boolean
  require_recommendation_approval?: boolean
  require_budget_approval?: boolean
  allow_live_collection?: boolean
}

export const autonomousResearchService = {
  getDashboard(organizationId?: string): Promise<AutonomousDashboardSummary> {
    const qs = buildQuery({ organization_id: organizationId })
    return apiRequest(`/autonomous-research/dashboard${qs}`)
  },

  listProjects(params: {
    organizationId?: string
    status?: AutonomousProjectStatus
    limit?: number
    offset?: number
  }): Promise<PaginatedResponse<AutonomousProject>> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest(`/autonomous-research/projects${qs}`)
  },

  getProjectDetail(projectId: string): Promise<AutonomousProjectDetail> {
    return apiRequest(`/autonomous-research/projects/${projectId}`)
  },

  createProject(payload: CreateAutonomousProjectPayload): Promise<AutonomousProjectDetail> {
    return apiRequest('/autonomous-research/projects', { method: 'POST', body: payload })
  },

  updateProject(
    projectId: string,
    payload: UpdateAutonomousProjectPayload,
  ): Promise<AutonomousProject> {
    return apiRequest(`/autonomous-research/projects/${projectId}`, {
      method: 'PATCH',
      body: payload,
    })
  },

  archiveProject(projectId: string): Promise<AutonomousProject> {
    return apiRequest(`/autonomous-research/projects/${projectId}/archive`, { method: 'POST' })
  },

  upsertObjective(
    projectId: string,
    payload: UpsertObjectivePayload,
  ): Promise<ResearchObjective> {
    return apiRequest(`/autonomous-research/projects/${projectId}/objective`, {
      method: 'PATCH',
      body: payload,
    })
  },

  generatePlan(
    projectId: string,
    payload: {
      objective_id?: string
      requested_agents?: string[]
      target_urls?: string[]
      budget_limits?: BudgetLimitsInput
      require_plan_approval?: boolean
    },
  ): Promise<ResearchExecutionPlan> {
    return apiRequest(`/autonomous-research/projects/${projectId}/plans`, {
      method: 'POST',
      body: payload,
    })
  },

  approvePlan(planId: string, reason?: string): Promise<ResearchExecutionPlan> {
    return apiRequest(`/autonomous-research/plans/${planId}/approve`, {
      method: 'POST',
      body: { reason: reason || null },
    })
  },

  startExecution(
    projectId: string,
    payload: StartAutonomousExecutionPayload,
  ): Promise<AutonomousExecutionSummary> {
    return apiRequest(`/autonomous-research/projects/${projectId}/executions`, {
      method: 'POST',
      body: payload,
    })
  },

  listExecutions(params: {
    organizationId?: string
    projectId?: string
    status?: string
    limit?: number
    offset?: number
  }): Promise<PaginatedResponse<AutonomousExecutionSummary>> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      project_id: params.projectId,
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest(`/autonomous-research/executions${qs}`)
  },

  getExecutionDetail(executionId: string): Promise<AutonomousExecutionDetail> {
    return apiRequest(`/autonomous-research/executions/${executionId}`)
  },

  getExecutionTrace(executionId: string): Promise<ExecutionTraceResponse> {
    return apiRequest(`/autonomous-research/executions/${executionId}/trace`)
  },

  getExecutionGovernanceStatus(executionId: string): Promise<ExecutionGovernanceStatus> {
    return apiRequest(`/autonomous-research/executions/${executionId}/status`)
  },

  pauseExecution(executionId: string, reason?: string): Promise<ExecutionGovernanceStatus> {
    return apiRequest(`/autonomous-research/executions/${executionId}/pause`, {
      method: 'POST',
      body: { reason: reason || 'Paused by operator' },
    })
  },

  resumeExecution(
    executionId: string,
    payload?: { approval_id?: string; reason?: string },
  ): Promise<ExecutionGovernanceStatus> {
    return apiRequest(`/autonomous-research/executions/${executionId}/resume`, {
      method: 'POST',
      body: payload ?? {},
    })
  },

  cancelExecution(executionId: string, reason?: string): Promise<ExecutionGovernanceStatus> {
    return apiRequest(`/autonomous-research/executions/${executionId}/cancel`, {
      method: 'POST',
      body: { reason: reason || 'Cancelled by operator' },
    })
  },

  listFindings(params: {
    executionId: string
    classification?: EvidenceClassification
    category?: FindingCategory
    qa_status?: string
    limit?: number
    offset?: number
  }): Promise<PaginatedResponse<ResearchFinding>> {
    const qs = buildQuery({
      classification: params.classification,
      category: params.category,
      qa_status: params.qa_status,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest(`/autonomous-research/executions/${params.executionId}/findings${qs}`)
  },

  listEvidence(params: {
    executionId: string
    source_type?: string
    limit?: number
    offset?: number
  }): Promise<PaginatedResponse<EvidenceLink>> {
    const qs = buildQuery({
      source_type: params.source_type,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest(`/autonomous-research/executions/${params.executionId}/evidence${qs}`)
  },

  listExecutionRecommendations(
    executionId: string,
    params?: { limit?: number; offset?: number },
  ): Promise<PaginatedResponse<ResearchRecommendation>> {
    const qs = buildQuery({ limit: params?.limit, offset: params?.offset })
    return apiRequest(`/autonomous-research/executions/${executionId}/recommendations${qs}`)
  },

  listRecommendations(params: {
    organizationId?: string
    limit?: number
    offset?: number
  }): Promise<PaginatedResponse<ResearchRecommendation>> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest(`/autonomous-research/recommendations${qs}`)
  },

  decideRecommendation(
    recommendationId: string,
    decision: 'approved' | 'rejected',
    reason?: string,
  ): Promise<ResearchRecommendation> {
    return apiRequest(`/autonomous-research/recommendations/${recommendationId}/decision`, {
      method: 'POST',
      body: { decision, reason: reason || null },
    })
  },

  createReport(executionId: string): Promise<AutonomousReport> {
    return apiRequest(`/autonomous-research/executions/${executionId}/report`, {
      method: 'POST',
    })
  },

  listReports(params: {
    organizationId?: string
    projectId?: string
    executionId?: string
    limit?: number
    offset?: number
  }): Promise<PaginatedResponse<AutonomousReport>> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      project_id: params.projectId,
      execution_id: params.executionId,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest(`/autonomous-research/reports${qs}`)
  },

  getReport(reportId: string): Promise<AutonomousReport> {
    return apiRequest(`/autonomous-research/reports/${reportId}`)
  },

  async exportReportBlob(reportId: string, format: 'json' | 'pdf'): Promise<Blob> {
    const qs = buildQuery({ format })
    const headers = new Headers()
    const token = authStorage.getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }
    const response = await fetch(
      `${API_BASE_URL}/autonomous-research/reports/${reportId}/export${qs}`,
      { headers },
    )
    if (!response.ok) {
      let msg = `Export failed with status ${response.status}`
      try {
        const err = (await response.json()) as { error?: { message?: string } }
        if (err?.error?.message) msg = err.error.message
      } catch {
        // Ignore non-JSON body on error fallback
      }
      throw new ApiClientError(msg, response.status, 'EXPORT_ERROR')
    }
    return response.blob()
  },

  triggerBlobDownload(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  },

  listApprovals(params: {
    organizationId?: string
    projectId?: string
    executionId?: string
    approvalType?: ApprovalType
    status?: ApprovalStatus
    limit?: number
    offset?: number
  }): Promise<PaginatedResponse<ApprovalRecord>> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      project_id: params.projectId,
      execution_id: params.executionId,
      approval_type: params.approvalType,
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest(`/autonomous-research/approvals${qs}`)
  },

  getApproval(approvalId: string): Promise<ApprovalRecord> {
    return apiRequest(`/autonomous-research/approvals/${approvalId}`)
  },

  getApprovalHistory(approvalId: string): Promise<ApprovalHistoryResponse> {
    return apiRequest(`/autonomous-research/approvals/${approvalId}/history`)
  },

  decideApproval(params: {
    approvalId: string
    decision: 'approved' | 'rejected'
    reason?: string
    expectedVersion?: number
    autoResume?: boolean
  }): Promise<ApprovalRecord> {
    const op = params.decision === 'approved' ? 'approve' : 'reject'
    return apiRequest(`/autonomous-research/approvals/${params.approvalId}/${op}`, {
      method: 'POST',
      body: {
        reason: params.reason || null,
        expected_version: params.expectedVersion ?? null,
        auto_resume: params.autoResume ?? true,
      },
    })
  },

  cancelApproval(params: {
    approvalId: string
    reason?: string
    expectedVersion?: number
  }): Promise<ApprovalRecord> {
    return apiRequest(`/autonomous-research/approvals/${params.approvalId}/cancel`, {
      method: 'POST',
      body: {
        reason: params.reason || null,
        expected_version: params.expectedVersion ?? null,
      },
    })
  },
}
