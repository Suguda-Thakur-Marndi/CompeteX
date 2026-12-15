import { Link } from 'react-router-dom'
import { ExternalLink, MessageSquareText, Star } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { EmptyState } from '@/components/EmptyState'
import { LoadingState } from '@/components/StatePanels'
import { StatCard } from '@/components/StatCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useReviewAnalytics } from '@/hooks/useAnalytics'
import { useAuth } from '@/hooks/useAuth'

export function ReviewsModule() {
  const { activeOrganization } = useAuth()
  const reviewQuery = useReviewAnalytics({ organizationId: activeOrganization?.id })

  if (reviewQuery.isLoading) {
    return <LoadingState label="Loading review intelligence..." />
  }

  const data = reviewQuery.data
  const observations = data?.observations ?? []
  const availability = data?.availability_status ?? 'unavailable'
  const topics = data?.topics ?? []
  const complaints = data?.repeated_complaints ?? []
  const featureRequests = data?.feature_requests ?? []
  const trends = data?.sentiment_trends ?? []
  const compComparisons = data?.competitor_comparisons ?? []

  const ratingHistogram = Object.entries(data?.rating_distribution ?? { '1': 0, '2': 0, '3': 0, '4': 0, '5': 0 }).map(
    ([star, count]) => ({ star: `${star}★`, count }),
  )

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label="Collected Reviews"
          value={data ? data.total_reviews : '—'}
          hint={data ? `Availability: ${availability}` : 'No authorized reviews loaded'}
          icon={MessageSquareText}
        />
        <StatCard
          label="Average Rating"
          value={
            data?.average_rating !== null && data?.average_rating !== undefined
              ? `${data.average_rating.toFixed(2)} / 5`
              : '—'
          }
          hint={
            availability === 'unavailable'
              ? 'No authorized customer rating data available'
              : 'Calculated deterministically over observed reviews'
          }
          icon={Star}
        />
        <StatCard
          label="Classified Topics"
          value={topics.length > 0 ? topics.length : '—'}
          hint={
            complaints.length > 0
              ? `${complaints.length} repeated negative topic(s)`
              : 'Topic classification over review text'
          }
          icon={MessageSquareText}
        />
      </div>

      {Array.isArray(data?.limitations) && data.limitations.length > 0 && observations.length > 0 && (
        <div className="rounded-md border border-border bg-[#0d1524] px-4 py-2.5 text-xs text-slate-300">
          {data.limitations[0]}
        </div>
      )}

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between gap-2">
            <div>
              <CardTitle>Sentiment & Rating Distribution</CardTitle>
              <CardDescription>
                Measured review statistics and deterministic topic classification across authorized
                sources
              </CardDescription>
            </div>
            <Badge
              variant={
                availability === 'available'
                  ? 'success'
                  : availability === 'partial'
                    ? 'warning'
                    : 'muted'
              }
            >
              {availability}
            </Badge>
          </div>
        </CardHeader>
        <CardContent>
          {observations.length === 0 ? (
            <EmptyState
              icon={MessageSquareText}
              badge="Source Unavailable"
              title="Customer review intelligence has not been collected yet"
              description={
                data?.unavailable_reason ||
                'Run autonomous research with a permitted product URL containing Schema.org reviews or configure an authorized review source.'
              }
              action={
                <Button asChild variant="secondary" size="sm">
                  <Link to="/research">Open Research Workspace</Link>
                </Button>
              }
            />
          ) : (
            <div className="grid gap-6 lg:grid-cols-2">
              <div className="space-y-2">
                <p className="text-xs font-semibold text-slate-300">Rating Distribution</p>
                <div className="h-52 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={ratingHistogram} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                      <CartesianGrid stroke="#1f2d45" strokeDasharray="3 3" vertical={false} />
                      <XAxis dataKey="star" stroke="#94a3b8" fontSize={12} tickLine={false} />
                      <YAxis allowDecimals={false} stroke="#94a3b8" fontSize={12} tickLine={false} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #1f2d45',
                          borderRadius: '6px',
                          color: '#f1f5f9',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="count" name="Reviews" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="space-y-2">
                <p className="text-xs font-semibold text-slate-300">Sentiment Over Time</p>
                <div className="h-52 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={trends} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                      <CartesianGrid stroke="#1f2d45" strokeDasharray="3 3" vertical={false} />
                      <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} tickLine={false} />
                      <YAxis allowDecimals={false} stroke="#94a3b8" fontSize={12} tickLine={false} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #1f2d45',
                          borderRadius: '6px',
                          color: '#f1f5f9',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="positive" stackId="s" fill="#10b981" name="Positive" />
                      <Bar dataKey="neutral" stackId="s" fill="#94a3b8" name="Neutral" />
                      <Bar dataKey="negative" stackId="s" fill="#ef4444" name="Negative" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {topics.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Review Topic Classification</CardTitle>
            <CardDescription>
              Deterministic mention counts across build quality, pricing, delivery, durability, and
              support
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Topic</TableHead>
                  <TableHead>Mentions</TableHead>
                  <TableHead>Positive / Neutral / Negative</TableHead>
                  <TableHead>Flags</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {topics.map((t) => (
                  <TableRow key={t.topic_key}>
                    <TableCell className="font-medium text-slate-100">{t.topic_label}</TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">{t.mention_count}</TableCell>
                    <TableCell className="font-mono text-xs tabular-nums">
                      <span className="text-emerald-300">+{t.positive_count}</span> /{' '}
                      <span className="text-slate-400">{t.neutral_count}</span> /{' '}
                      <span className="text-red-400">-{t.negative_count}</span>
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1.5">
                        {t.is_repeated_complaint && <Badge variant="danger">Repeated Complaint</Badge>}
                        {t.is_feature_request && <Badge variant="warning">Feature Request</Badge>}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {(complaints.length > 0 || featureRequests.length > 0) && (
        <div className="grid gap-4 md:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Repeated Customer Complaints</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {complaints.length === 0 ? (
                <p className="text-slate-400">No repeated negative topics (&gt;=2 mentions) detected.</p>
              ) : (
                complaints.map((c) => (
                  <div key={c.topic_key} className="rounded border border-red-500/25 bg-red-500/5 p-3">
                    <p className="font-semibold text-red-300">
                      {c.topic_label} ({c.negative_count} negative)
                    </p>
                    {c.sample_excerpts[0] && (
                      <p className="mt-1 text-slate-300">“{c.sample_excerpts[0]}”</p>
                    )}
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Detected Feature Requests</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {featureRequests.length === 0 ? (
                <p className="text-slate-400">No explicit feature request phrasing observed.</p>
              ) : (
                featureRequests.slice(0, 6).map((fr, idx) => (
                  <div key={idx} className="rounded border border-border bg-[#0d1524] p-3">
                    <p className="font-medium text-blue-300">{fr.product_title}</p>
                    <p className="mt-1 text-slate-300">“{fr.excerpt}”</p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {compComparisons.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Competitor Review Comparisons</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Competitor</TableHead>
                  <TableHead>Observed Reviews</TableHead>
                  <TableHead>Average Rating</TableHead>
                  <TableHead>Sentiment Split (+ / ~ / -)</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {compComparisons.map((cc, idx) => (
                  <TableRow key={cc.competitor_id ?? `${cc.competitor_name}-${idx}`}>
                    <TableCell className="font-medium text-slate-100">{cc.competitor_name}</TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">{cc.review_count}</TableCell>
                    <TableCell className="font-mono text-xs text-slate-200">
                      {cc.average_rating !== null ? `${cc.average_rating.toFixed(2)} / 5` : '—'}
                    </TableCell>
                    <TableCell className="font-mono text-xs tabular-nums">
                      <span className="text-emerald-300">{cc.positive_count}</span> /{' '}
                      <span className="text-slate-400">{cc.neutral_count}</span> /{' '}
                      <span className="text-red-400">{cc.negative_count}</span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Product</TableHead>
                <TableHead>Source</TableHead>
                <TableHead>Rating</TableHead>
                <TableHead>Sentiment</TableHead>
                <TableHead>Excerpt</TableHead>
                <TableHead>Reference</TableHead>
              </TableRow>
            </TableHeader>
            {observations.length > 0 && (
              <TableBody>
                {observations.map((obs, idx) => (
                  <TableRow key={`${obs.product_id}-${idx}`}>
                    <TableCell className="font-medium text-slate-100">
                      {obs.product_title}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-blue-300">
                      {obs.source_key}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-200">
                      {obs.rating_value !== null ? obs.rating_value.toFixed(1) : '—'}
                    </TableCell>
                    <TableCell>
                      <Badge variant="muted">{obs.sentiment}</Badge>
                    </TableCell>
                    <TableCell className="max-w-md truncate text-xs text-slate-300">
                      {obs.review_text || 'Aggregate rating only'}
                    </TableCell>
                    <TableCell>
                      <a
                        href={obs.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-blue-400 hover:text-blue-300"
                      >
                        Source
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            )}
          </Table>
        </CardContent>
      </Card>

      {data?.methodology && (
        <p className="text-[11px] text-slate-500">Methodology: {data.methodology}</p>
      )}
    </div>
  )
}
