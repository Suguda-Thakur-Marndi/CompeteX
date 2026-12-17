import { ApiClientError, apiRequest, authStorage } from './apiClient'
import type {
  AssumptionSourceType,
  SensitivityAnalysisResponse,
  SensitivitySweepVariableInput,
  SimulationComparison,
  SimulationResultMetric,
  SimulationRun,
  SimulationScenario,
  SimulationScenarioType,
} from '@/types/simulation'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, '') || 'http://localhost:8000/api/v1'

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '') continue
    search.set(k, String(v))
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export interface CreateScenarioPayload {
  organizationId: string
  name: string
  description?: string
  scenarioType: SimulationScenarioType
  marketId?: string
  productId?: string
  targetCurrency?: string
  configPayload: Record<string, unknown>
  assumptions?: Array<{
    assumption_key: string
    assumption_value: string
    unit?: string
    currency?: string
    source_type?: AssumptionSourceType
    source_reference?: string
  }>
}

export const simulationService = {
  listScenarios(params: {
    organizationId?: string
    scenarioType?: string
    limit?: number
    offset?: number
  }): Promise<{
    organization_id: string | null
    total_count: number
    scenarios: SimulationScenario[]
  }> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      scenario_type: params.scenarioType,
      limit: params.limit,
      offset: params.offset,
    })
    return apiRequest(`/simulations/scenarios${qs}`)
  },

  createScenario(payload: CreateScenarioPayload): Promise<SimulationScenario> {
    return apiRequest<SimulationScenario>('/simulations/scenarios', {
      method: 'POST',
      body: {
        organization_id: payload.organizationId,
        name: payload.name,
        description: payload.description || null,
        scenario_type: payload.scenarioType,
        market_id: payload.marketId || null,
        product_id: payload.productId || null,
        target_currency: payload.targetCurrency || null,
        config_payload: payload.configPayload,
        assumptions: payload.assumptions ?? [],
      },
    })
  },

  deleteScenario(params: { scenarioId: string; organizationId?: string }): Promise<void> {
    const qs = buildQuery({ organization_id: params.organizationId })
    return apiRequest(`/simulations/scenarios/${params.scenarioId}${qs}`, {
      method: 'DELETE',
    })
  },

  runScenario(params: {
    scenarioId: string
    organizationId?: string
    targetCurrency?: string
    effectiveDate?: string
    fxFallbackPolicy?: 'strict' | 'prior_available'
    includeAiInterpretation?: boolean
    idempotencyKey?: string
  }): Promise<SimulationRun> {
    return apiRequest<SimulationRun>(`/simulations/scenarios/${params.scenarioId}/run`, {
      method: 'POST',
      body: {
        organization_id: params.organizationId || null,
        target_currency: params.targetCurrency || null,
        effective_date: params.effectiveDate || null,
        fx_fallback_policy: params.fxFallbackPolicy ?? 'strict',
        include_ai_interpretation: params.includeAiInterpretation ?? true,
        idempotency_key: params.idempotencyKey || null,
      },
    })
  },

  listRuns(params: {
    organizationId?: string
    scenarioId?: string
    limit?: number
  }): Promise<{
    organization_id: string | null
    total_count: number
    runs: SimulationRun[]
  }> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      scenario_id: params.scenarioId,
      limit: params.limit,
    })
    return apiRequest(`/simulations/runs${qs}`)
  },

  getRun(params: { runId: string; organizationId?: string }): Promise<SimulationRun> {
    const qs = buildQuery({ organization_id: params.organizationId })
    return apiRequest<SimulationRun>(`/simulations/runs/${params.runId}${qs}`)
  },

  getRunResults(params: {
    runId: string
    organizationId?: string
  }): Promise<SimulationResultMetric[]> {
    const qs = buildQuery({ organization_id: params.organizationId })
    return apiRequest<SimulationResultMetric[]>(`/simulations/runs/${params.runId}/results${qs}`)
  },

  runSensitivity(params: {
    runId: string
    organizationId?: string
    variables: SensitivitySweepVariableInput[]
    targetMetricKey?: string
  }): Promise<SensitivityAnalysisResponse> {
    return apiRequest<SensitivityAnalysisResponse>(
      `/simulations/runs/${params.runId}/sensitivity`,
      {
        method: 'POST',
        body: {
          organization_id: params.organizationId || null,
          variables: params.variables,
          target_metric_key: params.targetMetricKey || null,
        },
      },
    )
  },

  listComparisons(params: { organizationId?: string }): Promise<{
    organization_id: string | null
    total_count: number
    comparisons: SimulationComparison[]
  }> {
    const qs = buildQuery({ organization_id: params.organizationId })
    return apiRequest(`/simulations/comparisons${qs}`)
  },

  createComparison(payload: {
    organizationId: string
    name: string
    description?: string
    runIds: string[]
    targetCurrency?: string
  }): Promise<SimulationComparison> {
    return apiRequest<SimulationComparison>('/simulations/comparisons', {
      method: 'POST',
      body: {
        organization_id: payload.organizationId,
        name: payload.name,
        description: payload.description || null,
        run_ids: payload.runIds,
        target_currency: payload.targetCurrency || null,
      },
    })
  },

  async exportRunBlob(params: {
    runId: string
    organizationId?: string
    format: 'json' | 'pdf'
  }): Promise<Blob> {
    const qs = buildQuery({
      organization_id: params.organizationId,
      format: params.format,
    })
    const headers = new Headers()
    const token = authStorage.getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }
    const response = await fetch(
      `${API_BASE_URL}/simulations/runs/${params.runId}/export${qs}`,
      { headers },
    )
    if (!response.ok) {
      throw new ApiClientError('Failed to export simulation run', response.status)
    }
    return response.blob()
  },

  async downloadRun(params: {
    runId: string
    organizationId?: string
    format: 'json' | 'pdf'
  }): Promise<void> {
    const blob = await this.exportRunBlob(params)
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `competex-simulation-${params.runId.slice(0, 8)}.${params.format}`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  },
}
