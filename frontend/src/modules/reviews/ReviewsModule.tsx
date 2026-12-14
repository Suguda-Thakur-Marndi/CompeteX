import { Link } from 'react-router-dom'
import { MessageSquareText, Star } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { StatCard } from '@/components/StatCard'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableHead, TableHeader, TableRow } from '@/components/ui/table'

export function ReviewsModule() {
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label="Collected Reviews"
          value="—"
          hint="Review collection not yet active"
          icon={MessageSquareText}
        />
        <StatCard
          label="Average Rating"
          value="—"
          hint="Requires collected customer reviews"
          icon={Star}
        />
        <StatCard
          label="Sentiment Coverage"
          value="—"
          hint="Awaiting review corpus"
          icon={MessageSquareText}
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Sentiment & Rating Distribution</CardTitle>
          <CardDescription>
            Customer review sentiment breakdown and theme extraction across competitor SKUs
          </CardDescription>
        </CardHeader>
        <CardContent>
          <EmptyState
            icon={MessageSquareText}
            badge="Awaiting Collection"
            title="Customer review intelligence has not been collected yet"
            description="Review scraping, rating aggregation, and aspect-level sentiment analysis will populate this workspace in a subsequent phase."
            action={
              <Button asChild variant="secondary" size="sm">
                <Link to="/research">View Research Projects</Link>
              </Button>
            }
          />
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Product</TableHead>
                <TableHead>Market</TableHead>
                <TableHead>Rating</TableHead>
                <TableHead>Sentiment</TableHead>
                <TableHead>Key Topic</TableHead>
                <TableHead>Published</TableHead>
              </TableRow>
            </TableHeader>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
