import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type CreateScenarioPayload, simulationService } from '@/services/simulationService'
import type { SensitivitySweepVariableInput } from '@/types/simulation'

export function useSimulationScenarios(params: {
  organizationId?: string | null
  scenarioType?: string
}) {
  return useQuery({
    queryKey: ['simulations', 'scenarios', params],
    queryFn: () =>
      simulationService.listScenarios({
        organizationId: params.organizationId ?? undefined,
        scenarioType: params.scenarioType,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useSimulationRuns(params: {
  organizationId?: string | null
  scenarioId?: string
}) {
  return useQuery({
    queryKey: ['simulations', 'runs', params],
    queryFn: () =>
      simulationService.listRuns({
        organizationId: params.organizationId ?? undefined,
        scenarioId: params.scenarioId,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useSimulationComparisons(params: { organizationId?: string | null }) {
  return useQuery({
    queryKey: ['simulations', 'comparisons', params],
    queryFn: () =>
      simulationService.listComparisons({
        organizationId: params.organizationId ?? undefined,
      }),
    enabled: params.organizationId !== undefined ? Boolean(params.organizationId) : true,
  })
}

export function useCreateAndRunScenario() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: {
      scenario: CreateScenarioPayload
      runOptions?: {
        targetCurrency?: string
        effectiveDate?: string
        fxFallbackPolicy?: 'strict' | 'prior_available'
        includeAiInterpretation?: boolean
      }
    }) => {
      const created = await simulationService.createScenario(input.scenario)
      const run = await simulationService.runScenario({
        scenarioId: created.id,
        organizationId: input.scenario.organizationId,
        targetCurrency: input.runOptions?.targetCurrency ?? input.scenario.targetCurrency,
        effectiveDate: input.runOptions?.effectiveDate,
        fxFallbackPolicy: input.runOptions?.fxFallbackPolicy,
        includeAiInterpretation: input.runOptions?.includeAiInterpretation,
      })
      return { scenario: created, run }
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['simulations'] })
    },
  })
}

export function useRunExistingScenario() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: {
      scenarioId: string
      organizationId?: string
      targetCurrency?: string
      fxFallbackPolicy?: 'strict' | 'prior_available'
    }) => simulationService.runScenario(input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['simulations'] })
    },
  })
}

export function useDeleteSimulationScenario() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: { scenarioId: string; organizationId?: string }) =>
      simulationService.deleteScenario(input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['simulations'] })
    },
  })
}

export function useRunSensitivity() {
  return useMutation({
    mutationFn: (input: {
      runId: string
      organizationId?: string
      variables: SensitivitySweepVariableInput[]
      targetMetricKey?: string
    }) => simulationService.runSensitivity(input),
  })
}

export function useCreateSimulationComparison() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: {
      organizationId: string
      name: string
      description?: string
      runIds: string[]
      targetCurrency?: string
    }) => simulationService.createComparison(input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['simulations', 'comparisons'] })
    },
  })
}
