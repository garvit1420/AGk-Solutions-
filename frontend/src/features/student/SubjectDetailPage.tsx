import { useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader } from '@/components/common'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { apiFetch } from '@/lib/api'
import { formatDate } from '@/lib/format'
import type { MyStats, MySubjectDetail } from '@/types/college'

export function SubjectDetailPage() {
  const { subjectId } = useParams()
  const [params] = useSearchParams()
  const term = params.get('term')
  const detail = useQuery({
    queryKey: ['my-subject', subjectId, term],
    queryFn: ({ signal }) => apiFetch<MySubjectDetail>(`/me/subjects/${subjectId}/`, { signal, query: { term } }),
  })
  const stats = useQuery({
    queryKey: ['my-stats', term ? Number(term) : null],
    queryFn: ({ signal }) => apiFetch<MyStats>('/me/stats/', { signal, query: { term } }),
  })
  const d = detail.data
  const figures = stats.data?.subjects.find((s) => s.subject_id === Number(subjectId))

  return (
    <div className="grid gap-6">
      <Link to="/student" className="flex w-fit items-center gap-1.5 text-sm text-muted-foreground hover:underline">
        <ArrowLeft className="size-4" aria-hidden /> My results
      </Link>
      <ErrorAlert error={detail.error} fallback="Could not load this subject." />
      {detail.isPending && <Skeleton className="h-64 rounded-xl" />}
      {d && (
        <>
          <PageHeader title={d.subject.name} description={`${d.subject.code} · ${d.term.name}`} />
          {figures && (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ['Your total', `${figures.marks} / ${figures.max} (${figures.percentage}%)`],
                ['Department mean', `${figures.mean}% ± ${figures.std_dev}`],
                ['Topper marks', `${figures.topper_marks} / ${figures.topper_max}`],
                ['Rank · percentile', `${figures.dept_rank} · ${figures.percentile}`],
              ].map(([label, value]) => (
                <Card key={label}>
                  <CardContent>
                    <div className="text-sm text-muted-foreground">{label}</div>
                    <div className="mt-1 text-lg font-semibold tabular-nums">{value}</div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
          <Card>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Paper</TableHead>
                    <TableHead>Date</TableHead>
                    <TableHead className="text-right">Marks</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.papers.map((p) => (
                    <TableRow key={p.id}>
                      <TableCell>{p.exam_name}</TableCell>
                      <TableCell>{formatDate(p.exam_date)}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {p.marks === null ? 'No marks' : `${p.marks} / ${p.max_marks}`}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
