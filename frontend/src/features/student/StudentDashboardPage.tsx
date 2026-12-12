import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'

import { ErrorAlert, PageHeader, Select } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ApiError, apiFetch } from '@/lib/api'
import type { MyStats, Topper } from '@/types/college'
import { Histogram } from './Histogram'

function StatCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <Card>
      <CardContent>
        <div className="text-sm text-muted-foreground">{label}</div>
        <div className="mt-1 text-2xl font-semibold tabular-nums">{value}</div>
        {sub && <div className="mt-1 text-xs text-muted-foreground">{sub}</div>}
      </CardContent>
    </Card>
  )
}

/** Marks only: nothing about who scored them. */
function TopperRow({ label, topper }: { label: string; topper: Topper }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium tabular-nums">
        {topper.marks} / {topper.max} ({topper.percentage}%)
      </span>
    </div>
  )
}

export function StudentDashboardPage() {
  const [term, setTerm] = useState<number | null>(null)
  const terms = useQuery({
    queryKey: ['my-terms'],
    queryFn: ({ signal }) => apiFetch<{ results: { id: number; name: string }[] }>('/me/terms/', { signal }),
  })
  const stats = useQuery({
    queryKey: ['my-stats', term],
    queryFn: ({ signal }) => apiFetch<MyStats>('/me/stats/', { signal, query: { term } }),
  })

  const noResult = stats.error instanceof ApiError && stats.error.status === 404
  const s = stats.data

  return (
    <div className="grid gap-6">
      <PageHeader
        title="My results"
        description={s?.term.name}
        actions={
          (terms.data?.results.length ?? 0) > 1 && (
            <Select
              aria-label="Term"
              value={term ?? terms.data?.results[0]?.id}
              onChange={(e) => setTerm(Number(e.target.value))}
            >
              {terms.data?.results.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          )
        }
      />

      {noResult ? (
        <Card>
          <CardContent className="py-8 text-center text-muted-foreground">
            Your results are not available yet.
          </CardContent>
        </Card>
      ) : (
        <ErrorAlert error={stats.error} fallback="Could not load your results." />
      )}
      {stats.isPending && <Skeleton className="h-96 rounded-xl" />}

      {s && (
        <>
          {s.stale && (
            <p className="text-sm text-muted-foreground">
              A mark has changed since these figures were computed. They will update after the next computation.
            </p>
          )}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Percentage"
              value={`${s.overall.percentage}%`}
              sub={`${s.overall.total} of ${s.overall.max_total} · grade ${s.overall.grade || '—'}`}
            />
            <StatCard
              label="Department rank"
              value={`${s.overall.dept_rank} / ${s.overall.dept_size}`}
              sub={`z-score ${s.overall.z_score}`}
            />
            <StatCard label="College rank" value={`${s.overall.college_rank} / ${s.overall.college_size}`} />
            <StatCard label="Percentile" value={s.overall.percentile.toFixed(1)} sub="in your department" />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle>Where you stand in your department</CardTitle>
                <CardDescription>
                  Mean {s.overall.mean}% · standard deviation {s.overall.std_dev} · variance {s.overall.variance}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <Histogram {...s.distribution} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Topper marks</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-3">
                {s.topper.department && <TopperRow label="Department" topper={s.topper.department} />}
                <TopperRow label="College" topper={s.topper.college} />
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Subjects</CardTitle>
              <CardDescription>Mean and standard deviation are in percentage points.</CardDescription>
            </CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Subject</TableHead>
                    <TableHead className="text-right">Marks</TableHead>
                    <TableHead className="text-right">Dept mean</TableHead>
                    <TableHead className="text-right">Std dev</TableHead>
                    <TableHead className="text-right">Topper</TableHead>
                    <TableHead className="text-right">Rank</TableHead>
                    <TableHead className="text-right">Percentile</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {s.subjects.map((row) => (
                    <TableRow key={row.subject_id}>
                      <TableCell>
                        <Link
                          className="font-medium text-primary hover:underline"
                          to={`/student/subjects/${row.subject_id}?term=${s.term.id}`}
                        >
                          {row.subject}
                        </Link>
                        {row.percentage < row.mean && (
                          <Badge variant="secondary" className="ml-2">
                            below mean
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">
                        {row.marks} / {row.max}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{row.mean}%</TableCell>
                      <TableCell className="text-right tabular-nums">{row.std_dev}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {row.topper_marks} / {row.topper_max}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{row.dept_rank}</TableCell>
                      <TableCell className="text-right tabular-nums">{row.percentile}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Feedback</CardTitle>
            </CardHeader>
            <CardContent className="leading-relaxed whitespace-pre-line">{s.feedback}</CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
