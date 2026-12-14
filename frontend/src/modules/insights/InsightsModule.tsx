import { Link } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

export function InsightsModule() {
  return (
    <Tabs defaultValue="all" className="space-y-5">
      <TabsList>
        <TabsTrigger value="all">All Briefs</TabsTrigger>
        <TabsTrigger value="pricing">Pricing Signals</TabsTrigger>
        <TabsTrigger value="assortment">Assortment Gaps</TabsTrigger>
        <TabsTrigger value="sentiment">Sentiment Shifts</TabsTrigger>
      </TabsList>

      <TabsContent value="all">
        <EmptyState
          icon={Sparkles}
          badge="Phase 1 Foundation"
          title="No AI market intelligence briefs generated yet"
          description="Autonomous intelligence synthesis activates once competitor catalogs, regional pricing, and customer reviews are collected in later phases."
          action={
            <Button asChild size="sm">
              <Link to="/research">Prepare Research Project</Link>
            </Button>
          }
        />
      </TabsContent>

      <TabsContent value="pricing">
        <EmptyState
          icon={Sparkles}
          title="No pricing signal insights available"
          description="Pricing anomaly briefs will appear here once regional price tracking data is collected."
        />
      </TabsContent>

      <TabsContent value="assortment">
        <EmptyState
          icon={Sparkles}
          title="No assortment gap insights available"
          description="Catalog comparison briefs require collected competitor product portfolios."
        />
      </TabsContent>

      <TabsContent value="sentiment">
        <EmptyState
          icon={Sparkles}
          title="No review sentiment insights available"
          description="Customer complaint and delight summaries require collected review data."
        />
      </TabsContent>
    </Tabs>
  )
}
