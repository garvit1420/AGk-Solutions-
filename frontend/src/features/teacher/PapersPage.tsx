import { useQuery } from '@tanstack/react-query'
import { Lock } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorAlert, PageHeader, ToneBadge } from '@/components/common'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { apiFetch } from '@/lib/api'
import { formatDate } from '@/lib/format'
import type { Paper } from '@/types/college'

export function PapersPage() {
  const papers = useQuery({
    queryKey: ['papers'],
    queryFn: ({ signal }) => apiFetch<{ results: Paper[] }>('/papers/', { signal }),
  })

  return (
    <div className="grid gap-6">
      <PageHeader title="My subjects" description="The subjects you are assigned to. Open a paper to enter marks." />
      <ErrorAlert error={papers.error} fallback="Could not load your papers." />
      {papers.isPending ? (
        <Skeleton className="h-64 rounded-xl" />
      ) : (
        <Card>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Subject</TableHead>
                  <TableHead>Paper</TableHead>
                  <TableHead>Section</TableHead>
                  <TableHead>Date</TableHead>
                  <TableHead className="text-right">Marked</TableHead>
                  <TableHead>Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {papers.data?.results.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell>
                      <Link className="font-medium text-primary hover:underline" to={`/teacher/papers/${p.id}`}>
                        {p.subject}
                      </Link>
                      <div className="text-xs text-muted-foreground">{p.term}</div>
                    </TableCell>
                    <TableCell>
                      {p.exam_name} · {Number(p.max_marks)} marks
                    </TableCell>
                    <TableCell>{p.section}</TableCell>
                    <TableCell>{formatDate(p.exam_date)}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {p.marked} / {p.students}
                    </TableCell>
                    <TableCell>
                      {p.locked ? (
                        <ToneBadge tone="neutral">
                          <Lock aria-hidden /> Locked
                        </ToneBadge>
                      ) : p.marked === p.students ? (
                        <ToneBadge tone="good">Complete</ToneBadge>
                      ) : (
                        <ToneBadge tone="warn">Pending</ToneBadge>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {papers.data?.results.length === 0 && (
              <p className="py-6 text-center text-muted-foreground">No papers are assigned to you yet.</p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
