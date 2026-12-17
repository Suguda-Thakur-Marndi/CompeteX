import { useState } from 'react'
import { Activity, Calculator, CheckCircle2, GitCompare, History, Layers } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { StatCard } from '@/components/StatCard'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/hooks/useAuth'
import { useProducts } from '@/hooks/useCollections'
import { useMarkets } from '@/hooks/useMarkets'
import {
  useCreateAndRunScenario,
  useCreateSimulationComparison,
  useDeleteSimulationScenario,
  useRunExistingScenario,
  useRunSensitivity,
  useSimulationComparisons,
  useSimulationRuns,
  useSimulationScenarios,
} from '@/hooks/useSimulations'
import { ScenarioBuilderPanel } from '@/modules/simulation/ScenarioBuilderPanel'
import { ScenarioComparisonPanel } from '@/modules/simulation/ScenarioComparisonPanel'
import { SimulationHistoryPanel } from '@/modules/simulation/SimulationHistoryPanel'
import { SimulationResultsPanel } from '@/modules/simulation/SimulationResultsPanel'
import type { SensitivityAnalysisResponse } from '@/types/simulation'

export function SimulationsModule() {
  const { activeOrganization } = useAuth()
  const orgId = activeOrganization?.id

  const scenariosQuery = useSimulationScenarios({ organizationId: orgId })
  const runsQuery = useSimulationRuns({ organizationId: orgId })
  const comparisonsQuery = useSimulationComparisons({ organizationId: orgId })
  const productsQuery = useProducts({ organizationId: orgId })
  const marketsQuery = useMarkets()

  const createAndRun = useCreateAndRunScenario()
  const rerunScenario = useRunExistingScenario()
  const deleteScenario = useDeleteSimulationScenario()
  const sensitivityMutation = useRunSensitivity()
  const createComparison = useCreateSimulationComparison()

  const [activeTab, setActiveTab] = useState('builder')
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null)
  const [sensitivityResult, setSensitivityResult] = useState<SensitivityAnalysisResponse | null>(
    null,
  )

  if (scenariosQuery.isLoading || runsQuery.isLoading) {
    return <LoadingState label="Loading strategy simulation workspace..." />
  }

  const loadErr = scenariosQuery.error || runsQuery.error
  if (loadErr) {
    return (
      <ErrorBanner
        title="Unable to load strategy simulations"
        message={loadErr instanceof Error ? loadErr.message : 'Unexpected backend error.'}
        onRetry={() => {
          void scenariosQuery.refetch()
          void runsQuery.refetch()
        }}
      />
    )
  }

  const scenarios = scenariosQuery.data?.scenarios ?? []
  const runs = runsQuery.data?.runs ?? []
  const comparisons = comparisonsQuery.data?.comparisons ?? []
  const products = productsQuery.data ?? []
  const markets = marketsQuery.data ?? []

  const completedRuns = runs.filter((r) => r.status === 'completed')
  const activeRun =
    runs.find((r) => r.id === selectedRunId) || (runs.length > 0 ? runs[0] : null)

  return (
    <div className="min-w-0 space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Saved Scenarios"
          value={scenariosQuery.data?.total_count ?? scenarios.length}
          hint="Tenant-isolated configurations"
          icon={Layers}
        />
        <StatCard
          label="Completed Runs"
          value={completedRuns.length}
          hint={`${runsQuery.data?.total_count ?? runs.length} total recorded runs`}
          icon={CheckCircle2}
        />
        <StatCard
          label="Saved Comparisons"
          value={comparisonsQuery.data?.total_count ?? comparisons.length}
          hint="Currency-aligned matrices"
          icon={GitCompare}
        />
        <StatCard
          label="Latest Confidence"
          value={
            activeRun?.confidence_score !== null && activeRun?.confidence_score !== undefined
              ? `${(activeRun.confidence_score * 100).toFixed(0)}%`
              : 'No Runs'
          }
          hint={activeRun?.confidence_tier ? `Tier: ${activeRun.confidence_tier}` : 'Run a scenario'}
          icon={Activity}
        />
      </div>

      <Tabs value={activeTab} onValueChange={setActiveTab} className="min-w-0 space-y-4">
        <TabsList className="flex h-auto max-w-full flex-wrap justify-start gap-1">
          <TabsTrigger value="builder">
            <Calculator className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Scenario Builder
          </TabsTrigger>
          <TabsTrigger value="results">
            Results & Sensitivity ({runs.length})
          </TabsTrigger>
          <TabsTrigger value="compare">
            <GitCompare className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Comparisons ({comparisons.length})
          </TabsTrigger>
          <TabsTrigger value="history">
            <History className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            History ({scenarios.length})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="builder">
          <ScenarioBuilderPanel
            organizationId={orgId}
            products={products}
            markets={markets}
            isSubmitting={createAndRun.isPending}
            errorMessage={
              createAndRun.error instanceof Error ? createAndRun.error.message : null
            }
            onSubmit={async ({
              organizationId,
              name,
              description,
              scenarioType,
              marketId,
              productId,
              targetCurrency,
              fxFallbackPolicy,
              effectiveDate,
              configPayload,
              assumptions,
            }) => {
              const out = await createAndRun.mutateAsync({
                scenario: {
                  organizationId,
                  name,
                  description,
                  scenarioType,
                  marketId,
                  productId,
                  targetCurrency,
                  configPayload,
                  assumptions,
                },
                runOptions: {
                  targetCurrency,
                  effectiveDate,
                  fxFallbackPolicy,
                },
              })
              setSelectedRunId(out.run.id)
              setSensitivityResult(null)
              setActiveTab('results')
            }}
          />
        </TabsContent>

        <TabsContent value="results">
          {!activeRun ? (
            <EmptyState
              icon={Calculator}
              badge="Simulation Results"
              title="No simulation runs executed yet"
              description="Create and run a scenario in Scenario Builder to inspect observed baselines, Decimal metrics, FX provenance, and sensitivity ranges."
            />
          ) : (
            <SimulationResultsPanel
              run={activeRun}
              sensitivityData={
                sensitivityResult?.simulation_run_id === activeRun.id ? sensitivityResult : null
              }
              isRunningSensitivity={sensitivityMutation.isPending}
              sensitivityError={
                sensitivityMutation.error instanceof Error
                  ? sensitivityMutation.error.message
                  : null
              }
              onRunSensitivity={async ({ runId, parameterKey, minValue, maxValue, step }) => {
                const res = await sensitivityMutation.mutateAsync({
                  runId,
                  organizationId: orgId,
                  variables: [
                    {
                      parameter_key: parameterKey,
                      min_value: minValue,
                      max_value: maxValue,
                      step,
                    },
                  ],
                })
                setSensitivityResult(res)
              }}
            />
          )}
        </TabsContent>

        <TabsContent value="compare">
          <ScenarioComparisonPanel
            organizationId={orgId}
            runs={runs}
            comparisons={comparisons}
            isCreating={createComparison.isPending}
            errorMessage={
              createComparison.error instanceof Error ? createComparison.error.message : null
            }
            onCreateComparison={async (input) => {
              await createComparison.mutateAsync(input)
            }}
          />
        </TabsContent>

        <TabsContent value="history">
          <SimulationHistoryPanel
            scenarios={scenarios}
            runs={runs}
            isMutating={rerunScenario.isPending || deleteScenario.isPending}
            onInspectRun={(runId) => {
              setSelectedRunId(runId)
              setSensitivityResult(null)
              setActiveTab('results')
            }}
            onRerunScenario={async (scenario) => {
              const run = await rerunScenario.mutateAsync({
                scenarioId: scenario.id,
                organizationId: orgId,
                targetCurrency: scenario.target_currency ?? undefined,
              })
              setSelectedRunId(run.id)
              setSensitivityResult(null)
              setActiveTab('results')
            }}
            onDeleteScenario={async (scenarioId) => {
              await deleteScenario.mutateAsync({
                scenarioId,
                organizationId: orgId,
              })
            }}
          />
        </TabsContent>
      </Tabs>
    </div>
  )
}
