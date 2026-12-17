import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Download, FileText, Plus } from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAuth } from '@/hooks/useAuth'
import { useMarkets } from '@/hooks/useMarkets'
import { useCreateExecutiveReport, useExecutiveReports } from '@/hooks/useStrategicIntelligence'
import { formatTimestamp } from '@/lib/utils'
import { strategicIntelligenceService } from '@/services/strategicIntelligenceService'

export function ExecutiveReportsModule() {
  const { activeOrganization } = useAuth()
  const marketsQuery = useMarkets()
  const reportsQuery = useExecutiveReports({ organizationId: activeOrganization?.id })
  const createMutation = useCreateExecutiveReport()

  const [title, setTitle] = useState('')
  const [reportType, setReportType] = useState<
    'executive_strategy' | 'pricing_brief' | 'competitor_brief' | 'product_gap_brief'
  >('executive_strategy')
  const [countryCode, setCountryCode] = useState('all')
  const [exportError, setExportError] = useState<string | null>(null)

  const handleGenerate = (e: React.FormEvent) => {
    e.preventDefault()
    if (!activeOrganization?.id) return
    createMutation.mutate(
      {
        organizationId: activeOrganization.id,
        title: title.trim() || undefined,
        reportType,
        countryCode: countryCode === 'all' ? undefined : countryCode,
        windowDays: 30,
        includeAiInterpretation: true,
      },
      {
        onSuccess: () => setTitle(''),
      },
    )
  }

  const handleExport = async (reportId: string, format: 'markdown' | 'html' | 'json' | 'pdf') => {
    setExportError(null)
    try {
      await strategicIntelligenceService.downloadReport({
        reportId,
        organizationId: activeOrganization?.id,
        format,
      })
    } catch (err) {
      setExportError(err instanceof Error ? err.message : 'Unable to export executive report')
    }
  }

  if (reportsQuery.isLoading) {
    return <LoadingState label="Loading executive strategy reports..." />
  }

  if (reportsQuery.isError) {
    return (
      <ErrorBanner
        message={reportsQuery.error?.message || 'Unable to load executive reports'}
        onRetry={() => void reportsQuery.refetch()}
      />
    )
  }

  const reports = reportsQuery.data?.reports ?? []
  const markets = marketsQuery.data ?? []

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Generate Executive Report</CardTitle>
          <CardDescription>
            Compile verified competitor profiles, pricing postures, product gaps, and evidence-weighted recommendations into an auditable brief.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleGenerate} className="grid gap-3 md:grid-cols-4">
            <Input
              placeholder="Optional report title..."
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              aria-label="Executive report title"
            />
            <Select
              value={reportType}
              onValueChange={(val) =>
                setReportType(
                  val as
                    | 'executive_strategy'
                    | 'pricing_brief'
                    | 'competitor_brief'
                    | 'product_gap_brief',
                )
              }
            >
              <SelectTrigger aria-label="Select report template">
                <SelectValue placeholder="Report Type" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="executive_strategy">Executive Strategy Brief</SelectItem>
                <SelectItem value="pricing_brief">Pricing Strategy Brief</SelectItem>
                <SelectItem value="competitor_brief">Competitor Landscape Brief</SelectItem>
                <SelectItem value="product_gap_brief">Product Positioning Brief</SelectItem>
              </SelectContent>
            </Select>
            <Select value={countryCode} onValueChange={setCountryCode}>
              <SelectTrigger aria-label="Select report market scope">
                <SelectValue placeholder="All Markets" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Markets</SelectItem>
                {markets.map((m) => (
                  <SelectItem key={m.id} value={m.country_code}>
                    {m.country_code} — {m.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button type="submit" disabled={createMutation.isPending || !activeOrganization?.id}>
              <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
              {createMutation.isPending ? 'Generating...' : 'Generate Report'}
            </Button>
          </form>
          {createMutation.isError && (
            <div className="mt-3">
              <ErrorBanner
                message={createMutation.error?.message || 'Report generation failed'}
              />
            </div>
          )}
        </CardContent>
      </Card>

      {exportError && <ErrorBanner message={exportError} />}

      {reports.length === 0 ? (
        <EmptyState
          icon={FileText}
          badge="No Reports Yet"
          title="No executive reports generated"
          description="Use the form above to compile an evidence-backed strategy report with exportable Markdown, HTML, and JSON artifacts."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {reports.map((report) => (
            <Card key={report.id}>
              <CardHeader className="pb-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="mb-1 flex flex-wrap gap-1.5">
                      <Badge variant="default">{report.report_type.replaceAll('_', ' ')}</Badge>
                      <Badge variant={report.ai_enhanced ? 'success' : 'muted'}>
                        {report.ai_enhanced ? 'AI Enhanced' : 'Deterministic'}
                      </Badge>
                    </div>
                    <CardTitle className="text-base">{report.title}</CardTitle>
                    <CardDescription>
                      Generated {formatTimestamp(report.generated_at)} · Confidence{' '}
                      {Math.round(report.overall_confidence * 100)}%
                    </CardDescription>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <p className="line-clamp-3 text-slate-300 leading-relaxed">
                  {report.executive_summary}
                </p>
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Button asChild size="sm" variant="default">
                    <Link to={`/reports/${report.id}`}>Open Brief</Link>
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => void handleExport(report.id, 'pdf')}
                  >
                    <Download className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                    PDF
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => void handleExport(report.id, 'markdown')}
                  >
                    Markdown
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => void handleExport(report.id, 'html')}
                  >
                    HTML
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => void handleExport(report.id, 'json')}
                  >
                    JSON
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
