import { Link } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAnalyticsInsights } from '@/hooks/useAnalytics'
import { useAuth } from '@/hooks/useAuth'
import { formatTimestamp } from '@/lib/utils'
import type { AnalyticsInsightItem } from '@/types/analytics'

function InsightGrid({
  insights,
  emptyTitle,
  emptyDescription,
}: {
  insights: AnalyticsInsightItem[]
  emptyTitle: string
  emptyDescription: string
}) {
  if (insights.length === 0) {
    return (
      <EmptyState
        icon={Sparkles}
        badge="Awaiting Synthesis"
        title={emptyTitle}
        description={emptyDescription}
        action={
          <Button asChild size="sm">
            <Link to="/research">Launch Autonomous Research</Link>
          </Button>
        }
      />
    )
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {insights.map((insight) => (
        <Card key={insight.id}>
          <CardHeader className="pb-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="mb-1.5 flex flex-wrap gap-1.5">
                  <Badge variant="muted">{insight.insight_type}</Badge>
                  <Badge variant="default">{insight.source_layer}</Badge>
                </div>
                <CardTitle className="text-base">{insight.title}</CardTitle>
              </div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-slate-400">
                  {(Number(insight.confidence_score) * 100).toFixed(0)}%
                </span>
                <Badge variant={insight.quality_status === 'verified' ? 'success' : 'warning'}>
                  {insight.quality_status}
                </Badge>
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <p className="text-slate-200 leading-relaxed">{insight.summary}</p>
            {insight.measured_facts.length > 0 && (
              <div>
                <p className="mb-1 font-semibold text-emerald-300">Measured Facts</p>
                <ul className="list-disc space-y-1 pl-4 text-slate-300">
                  {insight.measured_facts.map((fact, idx) => (
                    <li key={idx}>{fact}</li>
                  ))}
                </ul>
              </div>
            )}
            {insight.interpretations.length > 0 && (
              <div>
                <p className="mb-1 font-semibold text-blue-300">Interpretations</p>
                <ul className="list-disc space-y-1 pl-4 text-slate-400">
                  {insight.interpretations.map((interp, idx) => (
                    <li key={idx}>{interp}</li>
                  ))}
                </ul>
              </div>
            )}
            {insight.data_limitations.length > 0 && (
              <p className="text-[11px] text-amber-200/80">
                Limitations: {insight.data_limitations.join(' ')}
              </p>
            )}
            {insight.generated_at && (
              <p className="font-mono text-[10px] text-slate-500">
                Generated {formatTimestamp(insight.generated_at)}
              </p>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  )
}

export function InsightsModule() {
  const { activeOrganization } = useAuth()
  const insightsQuery = useAnalyticsInsights({ organizationId: activeOrganization?.id })

  if (insightsQuery.isLoading) {
    return <LoadingState label="Loading market intelligence insights..." />
  }

  if (insightsQuery.isError) {
    return (
      <ErrorBanner
        message={insightsQuery.error?.message || 'Unable to load AI insights'}
        onRetry={() => void insightsQuery.refetch()}
      />
    )
  }

  const allInsights = Array.isArray(insightsQuery.data?.insights)
    ? insightsQuery.data.insights
    : []
  const pricingInsights = allInsights.filter(
    (i) => i.insight_type === 'pricing' || i.insight_type === 'pricing_strategy',
  )
  const assortmentInsights = allInsights.filter(
    (i) =>
      i.insight_type === 'assortment' ||
      i.insight_type === 'positioning_gap' ||
      i.insight_type === 'positioning' ||
      i.insight_type === 'differentiation' ||
      i.insight_type === 'opportunity' ||
      i.insight_type === 'regional_comparison',
  )
  const sentimentInsights = allInsights.filter(
    (i) =>
      i.insight_type === 'sentiment' ||
      i.insight_type === 'complaint_summary' ||
      i.insight_type === 'review_availability',
  )

  return (
    <Tabs defaultValue="all" className="space-y-5">
      <TabsList>
        <TabsTrigger value="all">All Briefs ({allInsights.length})</TabsTrigger>
        <TabsTrigger value="pricing">Pricing Signals ({pricingInsights.length})</TabsTrigger>
        <TabsTrigger value="assortment">Positioning & Gaps ({assortmentInsights.length})</TabsTrigger>
        <TabsTrigger value="sentiment">Sentiment & Complaints ({sentimentInsights.length})</TabsTrigger>
      </TabsList>

      <TabsContent value="all">
        <InsightGrid
          insights={allInsights}
          emptyTitle="No AI market intelligence briefs generated yet"
          emptyDescription="Run autonomous multi-agent research in the Research Workspace to synthesize evidence-backed briefs."
        />
      </TabsContent>

      <TabsContent value="pricing">
        <InsightGrid
          insights={pricingInsights}
          emptyTitle="No pricing signal insights available"
          emptyDescription="Pricing anomaly briefs will appear here once regional price tracking data is analyzed."
        />
      </TabsContent>

      <TabsContent value="assortment">
        <InsightGrid
          insights={assortmentInsights}
          emptyTitle="No positioning or gap insights available"
          emptyDescription="Positioning and differentiation briefs require collected competitor portfolios."
        />
      </TabsContent>

      <TabsContent value="sentiment">
        <InsightGrid
          insights={sentimentInsights}
          emptyTitle="No review sentiment insights available"
          emptyDescription="Customer complaint and satisfaction summaries require authorized review observations."
        />
      </TabsContent>
    </Tabs>
  )
}
