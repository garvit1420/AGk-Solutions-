import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'

import { ErrorAlert, Select } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { ApiError, apiFetch } from '@/lib/api'
import type { QueryKind, SemesterSummary, SubjectStatus, Tabulation, TabulationRow } from '@/types/portal'
import { RaiseQueryDialog } from './RaiseQueryDialog'
import { StatCard } from './StatCard'
import { useMyQueries } from './useMyQueries'

const STATUS_LABEL: Record<SubjectStatus, string> = {
  pass: 'Pass',
  backlog: 'Backlog',
  incomplete: 'Incomplete',
}

function StatusBadge({ status }: { status: SubjectStatus }) {
  const variant = status === 'pass' ? 'secondary' : status === 'backlog' ? 'destructive' : 'outline'
  return <Badge variant={variant}>{STATUS_LABEL[status]}</Badge>
}

const shown = (value: number | null) => value ?? '—'

export function TabulationTab() {
  const { term_label } = useCurrentUser()
  const [chosen, setChosen] = useState<number | null>(null)
  const semesters = useQuery({
    queryKey: ['my-semesters'],
    queryFn: ({ signal }) => apiFetch<{ results: SemesterSummary[] }>('/me/semesters/', { signal }),
  })
  // Opens on the semester being studied now, not the last published one.
  const wanted = chosen ?? semesters.data?.results.at(-1)?.semester
  const sheet = useQuery({
    queryKey: ['my-tabulation', wanted],
    queryFn: ({ signal }) => apiFetch<Tabulation>('/me/tabulation/', { signal, query: { semester: wanted } }),
    // Without any semester the request still runs, to report that there is nothing yet.
    enabled: !semesters.isPending,
  })

  const options = useMyQueries().data?.options
  const [raising, setRaising] = useState<{ kind: QueryKind; row: TabulationRow } | null>(null)
  // Read once: a query window does not open or close while someone is looking.
  const [now] = useState(() => Date.now())
  const isOpen = (row: TabulationRow) =>
    row.query_open_until !== null && new Date(row.query_open_until).getTime() > now
  const anyOpen = sheet.data?.subjects.some(isOpen) ?? false

  const noResult = sheet.error instanceof ApiError && sheet.error.status === 404
  const t = sheet.data

  if (noResult) {
    return (
      <Card>
        <CardContent className="py-8 text-center text-muted-foreground">
          Your results are not available yet.
        </CardContent>
      </Card>
    )
  }

  return (
    <div className="grid gap-4">
      {(semesters.data?.results.length ?? 0) > 1 && (
        <Select
          aria-label={term_label}
          className="justify-self-start"
          value={chosen ?? t?.semester ?? ''}
          onChange={(e) => setChosen(Number(e.target.value))}
        >
          {semesters.data?.results.map((s) => (
            <option key={s.semester} value={s.semester}>
              {term_label} {s.semester}
              {s.published ? '' : ' (not yet published)'}
            </option>
          ))}
        </Select>
      )}
      <ErrorAlert error={sheet.error} fallback="Could not load your marks." />
      {sheet.isPending && <Skeleton className="h-96 rounded-xl" />}

      {t && (
        <>
          {!t.published && (
            <p className="text-sm text-muted-foreground">
              These marks are provisional: the college has not published this result yet.
            </p>
          )}
          {t.stale && (
            <p className="text-sm text-muted-foreground">
              A mark has changed since these figures were computed. They will update after the next computation.
            </p>
          )}
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatCard label="SGPA" value={shown(t.sgpa)} sub={`${term_label} ${t.semester}`} />
            <StatCard label="CGPA" value={shown(t.cgpa)} sub="cumulative" />
            <StatCard label="Credits earned" value={`${t.credits_earned} / ${t.credits_total}`} />
            <StatCard label="Result" value={STATUS_LABEL[t.status]} />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>
                {term_label} {t.semester} tabulation
              </CardTitle>
              <CardDescription>A dash means there is no such paper, or the mark is not entered yet.</CardDescription>
            </CardHeader>
            <CardContent>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Subject</TableHead>
                    {t.papers.map((paper) => (
                      <TableHead key={paper.name} className="text-right">
                        {paper.name}
                        <span className="block text-xs font-normal text-muted-foreground">out of {paper.max}</span>
                      </TableHead>
                    ))}
                    <TableHead className="text-right">Total</TableHead>
                    <TableHead>Grade</TableHead>
                    <TableHead className="text-right">Grade point</TableHead>
                    <TableHead className="text-right">Credits</TableHead>
                    <TableHead>Status</TableHead>
                    {anyOpen && <TableHead className="text-right">Queries</TableHead>}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {t.subjects.map((row) => (
                    <TableRow key={row.id}>
                      <TableCell>
                        <div className="font-medium">{row.subject}</div>
                        <div className="text-xs text-muted-foreground">
                          {row.code}
                          {row.attempt > 1 && ` · attempt ${row.attempt}`}
                        </div>
                      </TableCell>
                      {t.papers.map((paper) => (
                        <TableCell key={paper.name} className="text-right tabular-nums">
                          {row.papers[paper.name] ?? '—'}
                        </TableCell>
                      ))}
                      <TableCell className="text-right tabular-nums">
                        {row.total === null ? '—' : `${row.total} / ${row.max}`}
                      </TableCell>
                      <TableCell>
                        {row.grade || row.expected_grade || '—'}
                        {!row.grade && row.expected_grade && (
                          <span className="block text-xs text-muted-foreground">so far</span>
                        )}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">
                        {shown(row.grade_point ?? row.expected_grade_point)}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{row.credits}</TableCell>
                      <TableCell>
                        <StatusBadge status={row.status} />
                      </TableCell>
                      {anyOpen && options && (
                        <TableCell className="text-right">
                          {isOpen(row) && (
                            <div className="flex justify-end gap-1">
                              <Button size="sm" variant="outline" onClick={() => setRaising({ kind: 'discrepancy', row })}>
                                Report discrepancy
                              </Button>
                              <Button size="sm" variant="ghost" onClick={() => setRaising({ kind: 'reevaluation', row })}>
                                Re-evaluation
                              </Button>
                              {options.copy_view_enabled && (
                                <Button size="sm" variant="ghost" onClick={() => setRaising({ kind: 'copy_view', row })}>
                                  View copy
                                </Button>
                              )}
                            </div>
                          )}
                        </TableCell>
                      )}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          {t.backlogs.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Backlog subjects</CardTitle>
                <CardDescription>A later passing attempt clears a subject from this list.</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-2 text-sm">
                {t.backlogs.map((b) => (
                  <div key={b.subject_id} className="flex justify-between gap-3">
                    <span>
                      {b.subject} <span className="text-muted-foreground">({b.code})</span>
                    </span>
                    <span className="text-muted-foreground">
                      {term_label} {b.semester} · {b.attempts} attempt{b.attempts > 1 ? 's' : ''}
                    </span>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </>
      )}
      {raising && options && (
        <RaiseQueryDialog
          kind={raising.kind}
          options={options}
          subjectResult={{ id: raising.row.id, subject: raising.row.subject }}
          onClose={() => setRaising(null)}
        />
      )}
    </div>
  )
}
