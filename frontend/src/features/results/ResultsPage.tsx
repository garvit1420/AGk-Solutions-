import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Calculator, FileText, IdCard, Printer, Send } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader, Select, SuccessAlert, ToneBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useSections } from '@/features/school/queries'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import type { ResultList, ResultRow } from '@/types/api'

import { ResultsTabs } from './ResultsTabs'

function outcomeBadge(r: ResultRow) {
  if (r.status === 'withheld') return <ToneBadge tone="warn">Withheld</ToneBadge>
  if (r.outcome === 'incomplete') return <ToneBadge tone="warn">Incomplete</ToneBadge>
  if (r.outcome === 'fail') return <ToneBadge tone="bad">Fail ({r.subjects_failed})</ToneBadge>
  return <ToneBadge tone="good">Pass</ToneBadge>
}

export function ResultsPage() {
  const user = useCurrentUser()
  const { termId, term } = useTerm()
  const queryClient = useQueryClient()
  const sections = useSections()
  // Kept in the URL so returning from a printed sheet keeps the same section.
  const [params, setParams] = useSearchParams()
  // A class teacher opens on their own section.
  const section = params.get('section') ?? String(user.class_sections[0]?.id ?? '')
  const setSection = (value: string) => setParams(value ? { section: value } : {}, { replace: true })
  const [notice, setNotice] = useState<string | null>(null)

  const results = useQuery({
    queryKey: ['results', termId, section],
    queryFn: ({ signal }) => apiFetch<ResultList>('/results/', { signal, query: { term: termId, section } }),
  })
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['results'] })
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
  }
  const compute = useMutation({
    mutationFn: () => apiFetch<{ computed: number }>('/results/compute/', { method: 'POST', body: { term: termId } }),
    onSuccess: (r) => {
      setNotice(`Computed draft results for ${r.computed} students.`)
      refresh()
    },
  })
  const publish = useMutation({
    mutationFn: () => apiFetch<{ published: number }>('/results/publish/', { method: 'POST', body: { term: termId } }),
    onSuccess: (r) => {
      setNotice(`Published ${r.published} results. This term's marks are now locked.`)
      refresh()
      void queryClient.invalidateQueries({ queryKey: ['exams'] })
    },
  })

  const counts = results.data?.counts ?? {}
  const canCompute = user.role === 'admin' || user.role === 'principal'
  const canPublish = user.role === 'principal'
  const printQuery = `term=${termId}&section=${section}`

  return (
    <div className="grid gap-4">
      <ResultsTabs />
      <PageHeader
        title="Term results"
        description={`${term.name}: draft ${counts.draft ?? 0} · published ${counts.published ?? 0} · withheld ${counts.withheld ?? 0}`}
        actions={
          <>
            {canCompute && (
              <Button variant="outline" onClick={() => compute.mutate()} disabled={compute.isPending}>
                <Calculator aria-hidden /> Compute results
              </Button>
            )}
            {canPublish && (
              <Button
                onClick={() => {
                  if (window.confirm('Publish all draft results? Marks for this term will be locked.')) publish.mutate()
                }}
                disabled={publish.isPending}
              >
                <Send aria-hidden /> Publish
              </Button>
            )}
          </>
        }
      />
      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={compute.error ?? publish.error} />

      <Card className="py-4">
        <CardContent className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">
            Section
            <Select value={section} onChange={(e) => setSection(e.target.value)}>
              <option value="">All sections</option>
              {sections.data?.results.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.class_name} - {s.name}
                </option>
              ))}
            </Select>
          </label>
          {section ? (
            <div className="flex flex-wrap gap-2">
              <Link to={`/print/ptm?${printQuery}`} className={buttonVariants({ variant: 'outline' })}>
                <Printer aria-hidden /> PTM sheet
              </Link>
              {user.features.fees && (
                <Link to={`/print/admit-cards?${printQuery}`} className={buttonVariants({ variant: 'outline' })}>
                  <IdCard aria-hidden /> Admit cards
                </Link>
              )}
            </div>
          ) : (
            <span className="pb-1.5 text-sm text-muted-foreground">
              Choose a section for its PTM sheet{user.features.fees ? ' and admit cards' : ''}.
            </span>
          )}
        </CardContent>
      </Card>

      <ErrorAlert error={results.error} fallback="Could not load results." />
      <Card className="py-0">
        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Student</TableHead>
                <TableHead>Section</TableHead>
                <TableHead className="text-right">Total</TableHead>
                <TableHead className="text-right">%</TableHead>
                <TableHead>Grade</TableHead>
                <TableHead>Result</TableHead>
                {user.features.attendance && (
                  <TableHead className="hidden text-right md:table-cell">Attendance</TableHead>
                )}
                <TableHead className="pr-4 text-right">Report card</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {results.isPending &&
                Array.from({ length: 8 }, (_, i) => (
                  <TableRow key={i}>
                    <TableCell colSpan={8} className="px-4">
                      <Skeleton className="h-5" />
                    </TableCell>
                  </TableRow>
                ))}
              {results.data?.results.length === 0 && (
                <TableRow>
                  <TableCell colSpan={8} className="py-10 text-center text-muted-foreground">
                    No results yet. Run the discrepancy check, then compute results.
                  </TableCell>
                </TableRow>
              )}
              {results.data?.results.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="pl-4">
                    <div className="font-medium">{r.student}</div>
                    <div className="font-mono text-xs text-muted-foreground">{r.admission_number}</div>
                  </TableCell>
                  <TableCell>
                    {r.section} · {r.roll_number}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {Number(r.total_obtained)}/{Number(r.total_max)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{r.percent}</TableCell>
                  <TableCell className="font-medium">{r.grade}</TableCell>
                  <TableCell>
                    {outcomeBadge(r)}
                    {r.status === 'draft' && <span className="ml-1 text-xs text-muted-foreground">draft</span>}
                  </TableCell>
                  {user.features.attendance && (
                    <TableCell className="hidden text-right tabular-nums md:table-cell">
                      {r.attendance_percent ? `${r.attendance_percent}%` : '—'}
                    </TableCell>
                  )}
                  <TableCell className="pr-4 text-right">
                    <Link
                      to={`/print/report-card/${r.id}`}
                      className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
                    >
                      <FileText className="size-3.5" aria-hidden /> View
                    </Link>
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
