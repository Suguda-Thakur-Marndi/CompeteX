import { useState } from 'react'
import { ArrowLeft, Download, ExternalLink } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { PageHeader } from '@/components/PageHeader'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { useAuth } from '@/hooks/useAuth'
import { useExecutiveReportDetail } from '@/hooks/useStrategicIntelligence'
import { formatTimestamp } from '@/lib/utils'
import { strategicIntelligenceService } from '@/services/strategicIntelligenceService'

export function ExecutiveReportDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const { activeOrganization } = useAuth()
  const [exportError, setExportError] = useState<string | null>(null)
  const reportQuery = useExecutiveReportDetail({
    reportId: id,
    organizationId: activeOrganization?.id,
  })

  if (reportQuery.isLoading) {
    return <LoadingState label="Loading executive report brief..." />
  }

  if (reportQuery.isError || !reportQuery.data) {
    return (
      <ErrorBanner
        message={reportQuery.error?.message || 'Unable to load executive report'}
        onRetry={() => void reportQuery.refetch()}
      />
    )
  }

  const report = reportQuery.data

  const handleExport = async (format: 'pdf' | 'markdown' | 'html' | 'json') => {
    setExportError(null)
    try {
      await strategicIntelligenceService.downloadReport({
        reportId: report.id,
        organizationId: activeOrganization?.id,
        format,
      })
    } catch (err) {
      setExportError(err instanceof Error ? err.message : 'Unable to export executive report')
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`Executive Brief · ${report.report_type.replaceAll('_', ' ')}`}
        title={report.title}
        description={`Generated ${formatTimestamp(report.generated_at)} · Confidence ${Math.round(report.overall_confidence * 100)}%`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" size="sm" onClick={() => void handleExport('pdf')}>
              <Download className="mr-1.5 h-4 w-4" aria-hidden="true" />
              Export PDF
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => void handleExport('markdown')}
            >
              Markdown
            </Button>
            <Button asChild size="sm" variant="outline">
              <Link to="/reports">
                <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
                Back to Reports
              </Link>
            </Button>
          </div>
        }
      />
      {exportError && <ErrorBanner message={exportError} />}

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle className="text-base">Executive Summary</CardTitle>
            <Badge variant={report.ai_enhanced ? 'default' : 'muted'}>
              {report.ai_enhanced ? `AI Enhanced (${report.ai_provider})` : 'Deterministic Only'}
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="text-sm text-slate-200 leading-relaxed">
          {report.executive_summary}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Full Report Markdown</CardTitle>
        </CardHeader>
        <CardContent>
          <pre className="max-h-[540px] overflow-auto whitespace-pre-wrap rounded-md border border-border bg-[#0c1320] p-4 font-mono text-xs text-slate-200">
            {report.markdown_content}
          </pre>
        </CardContent>
      </Card>

      {report.evidence_refs.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Verified Evidence Appendix ({report.evidence_refs.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {report.evidence_refs.map((ev, idx) =>
              ev.source_url ? (
                <a
                  key={idx}
                  href={ev.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 rounded border border-border px-2.5 py-1 text-xs text-blue-300 hover:bg-slate-800"
                >
                  {ev.label}
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
              ) : (
                <Badge key={idx} variant="muted">
                  {ev.label}
                </Badge>
              ),
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
