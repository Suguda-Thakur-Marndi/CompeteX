import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Compass, Search } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Table, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAuth } from '@/hooks/useAuth'
import { useMarkets } from '@/hooks/useMarkets'
import { useProjects } from '@/hooks/useProjects'

export function CompetitorsModule() {
  const { activeOrganization } = useAuth()
  const projectsQuery = useProjects(activeOrganization?.id)
  const marketsQuery = useMarkets()
  const [selectedProjectId, setSelectedProjectId] = useState<string>('all')
  const [selectedMarketId, setSelectedMarketId] = useState<string>('all')
  const [query, setQuery] = useState('')

  const projects = projectsQuery.data ?? []
  const markets = marketsQuery.data ?? []

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 md:flex-row md:items-center">
        <div className="relative w-full md:max-w-xs">
          <Search
            className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500"
            aria-hidden="true"
          />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search competitors or domains..."
            aria-label="Search competitors"
            className="pl-9"
          />
        </div>

        <Select value={selectedProjectId} onValueChange={setSelectedProjectId}>
          <SelectTrigger className="w-full md:w-56" aria-label="Filter by research project">
            <SelectValue placeholder="All projects" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Research Projects</SelectItem>
            {projects.map((project) => (
              <SelectItem key={project.id} value={project.id}>
                {project.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select value={selectedMarketId} onValueChange={setSelectedMarketId}>
          <SelectTrigger className="w-full md:w-48" aria-label="Filter by market">
            <SelectValue placeholder="All markets" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All Markets</SelectItem>
            {markets.map((market) => (
              <SelectItem key={market.id} value={market.id}>
                {market.code} — {market.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Brand / Competitor</TableHead>
                <TableHead>Primary Domain</TableHead>
                <TableHead>Target Market</TableHead>
                <TableHead>Category</TableHead>
                <TableHead>Tracked Products</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
          </Table>
          <div className="p-5">
            <EmptyState
              icon={Compass}
              badge="Awaiting Collection"
              title="No competitor records have been collected yet"
              description="Autonomous competitor discovery is scheduled for Phase 2+. Define your research scope and target markets in the Research Workspace to prepare for discovery."
              action={
                <Button asChild size="sm">
                  <Link to="/research">Open Research Workspace</Link>
                </Button>
              }
            />
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
