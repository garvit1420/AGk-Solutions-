import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader, Select } from '@/components/common'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { QueryStatusBadge } from '@/features/queries/parts'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type { QueryRow } from '@/types/portal'

interface Inbox {
  results: (QueryRow & { student: string; admission_number: string })[]
  subjects: { id: number; name: string }[]
  is_exam_cell: boolean
}

const STATUSES = [
  ['submitted', 'Submitted'],
  ['under_review', 'Under review'],
  ['resolved', 'Resolved'],
  ['rejected', 'Rejected'],
  ['withdrawn', 'Withdrawn'],
] as const
const KINDS = [
  ['discrepancy', 'Discrepancy'],
  ['reevaluation', 'Re-evaluation'],
  ['copy_view', 'Answer sheet viewing'],
  ['profile_correction', 'Profile correction'],
] as const

export function QueryInboxPage() {
  const [params, setParams] = useSearchParams()
  const filters = {
    status: params.get('status'),
    kind: params.get('kind'),
    subject: params.get('subject'),
  }
  const inbox = useQuery({
    queryKey: ['queries', filters],
    queryFn: ({ signal }) => apiFetch<Inbox>('/queries/', { signal, query: filters }),
    refetchInterval: 30_000,
  })

  function set(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Queries"
        description={
          inbox.data?.is_exam_cell ? 'Exam cell: every query in the college.' : 'Queries on the subjects you teach.'
        }
      />
      <div className="flex flex-wrap gap-2">
        <Select aria-label="Status" value={filters.status ?? ''} onChange={(e) => set('status', e.target.value)}>
          <option value="">Any status</option>
          {STATUSES.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
        <Select aria-label="Kind" value={filters.kind ?? ''} onChange={(e) => set('kind', e.target.value)}>
          <option value="">Any kind</option>
          {KINDS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
        <Select aria-label="Subject" value={filters.subject ?? ''} onChange={(e) => set('subject', e.target.value)}>
          <option value="">Any subject</option>
          {inbox.data?.subjects.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
      </div>
      <ErrorAlert error={inbox.error} fallback="Could not load the queries." />
      {inbox.isPending && <Skeleton className="h-64 rounded-xl" />}
      {inbox.data && (
        <Card>
          <CardContent>
            {inbox.data.results.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted-foreground">No queries to show.</p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Query</TableHead>
                    <TableHead>Student</TableHead>
                    <TableHead>Subject</TableHead>
                    <TableHead>Raised</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {inbox.data.results.map((q) => (
                    <TableRow key={q.id}>
                      <TableCell>
                        <Link className="font-medium text-primary hover:underline" to={`/teacher/queries/${q.id}`}>
                          #{q.id} {q.kind_label}
                        </Link>
                        <div className="text-xs text-muted-foreground">{q.category_label}</div>
                      </TableCell>
                      <TableCell>
                        {q.student}
                        <div className="text-xs text-muted-foreground">{q.admission_number}</div>
                      </TableCell>
                      <TableCell>{q.subject ?? '—'}</TableCell>
                      <TableCell>{formatDateTime(q.created_at)}</TableCell>
                      <TableCell>
                        <QueryStatusBadge status={q.status} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
