import { Database, ShieldCheck } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useSources } from '@/hooks/useCollections'
import { formatTimestamp } from '@/lib/utils'

export function SourcesModule() {
  const sourcesQuery = useSources()

  if (sourcesQuery.isLoading) {
    return <LoadingState label="Loading configured data sources..." />
  }

  if (sourcesQuery.isError) {
    return (
      <ErrorBanner
        message={sourcesQuery.error?.message || 'Unable to load data sources'}
        onRetry={() => void sourcesQuery.refetch()}
      />
    )
  }

  const sources = sourcesQuery.data ?? []

  if (sources.length === 0) {
    return (
      <EmptyState
        icon={Database}
        title="No data sources registered yet"
        description="Registered API connectors and permitted structured data feeds will appear here."
      />
    )
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-blue-400" aria-hidden="true" />
            <CardTitle>Permitted Data Source Connectors</CardTitle>
          </div>
          <CardDescription>
            Authorized APIs and structured feeds registered for data acquisition (note: 4 active
            target country profiles do not equate to comprehensive global retail coverage; see
            per-connector scope below)
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Source</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Supported Markets</TableHead>
                <TableHead>Methods</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Last Collected</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sources.map((source) => (
                <TableRow key={source.id}>
                  <TableCell>
                    <div className="space-y-1">
                      <p className="font-medium text-slate-100">{source.name}</p>
                      <p className="font-mono text-[11px] text-slate-400">{source.base_url}</p>
                      {source.permissions_notes && (
                        <p className="max-w-lg text-xs text-slate-400 leading-relaxed">
                          {source.permissions_notes}
                        </p>
                      )}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Badge variant="muted">{source.source_type}</Badge>
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      {source.supported_countries.map((code) => (
                        <Badge key={code} variant="default">
                          {code}
                        </Badge>
                      ))}
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      {source.supported_methods.map((method) => (
                        <Badge key={method} variant="muted">
                          {method}
                        </Badge>
                      ))}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Badge variant={source.is_active ? 'success' : 'muted'}>
                      {source.is_active ? 'Active' : 'Disabled'}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                    {source.last_collected_at ? formatTimestamp(source.last_collected_at) : 'Never'}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
