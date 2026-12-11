import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, FileText, Loader2, Save, Wand2 } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader, Select, SuccessAlert, ToneBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import type { ClassSheet, ClassSheetCell, ClassSheetResult, ClassSheetStudent } from '@/types/api'

function Cell({ cell }: { cell: ClassSheetCell | undefined }) {
  if (!cell || cell.obtained === null) {
    return (
      <span className="text-amber-600" title="No marks entered yet">
        —
      </span>
    )
  }
  if (cell.absent) return <span title="Absent">AB</span>
  return (
    <span
      className={cell.complete ? 'tabular-nums' : 'text-amber-600 tabular-nums'}
      title={cell.complete ? undefined : 'Some marks for this subject are still missing'}
    >
      {Number(cell.obtained)}
      {!cell.complete && '*'}
    </span>
  )
}

function resultBadge(r: ClassSheetResult) {
  if (r.status === 'withheld') return <ToneBadge tone="warn">Withheld</ToneBadge>
  if (r.outcome === 'incomplete') return <ToneBadge tone="warn">Incomplete</ToneBadge>
  if (r.outcome === 'fail') return <ToneBadge tone="bad">Fail</ToneBadge>
  return <ToneBadge tone="good">Pass</ToneBadge>
}

/**
 * The class teacher's page: every subject's marks for their section side by
 * side, draft report cards for the class, and a remark for each child.
 */
export function MyClassPage() {
  const queryClient = useQueryClient()
  const { termId, term } = useTerm()
  const [params, setParams] = useSearchParams()
  const section = params.get('section') ?? ''
  const [notice, setNotice] = useState<string | null>(null)

  const sheet = useQuery({
    queryKey: ['class-sheet', termId, section],
    queryFn: ({ signal }) => apiFetch<ClassSheet>('/class/sheet/', { signal, query: { term: termId, section } }),
  })

  const make = useMutation({
    mutationFn: (sectionId: number) =>
      apiFetch<{ computed: number }>('/class/compute/', { method: 'POST', body: { term: termId, section: sectionId } }),
    onMutate: () => setNotice(null),
    onSuccess: (r) => {
      setNotice(`Report cards made for ${r.computed} students. Open any one to check it.`)
      void queryClient.invalidateQueries({ queryKey: ['class-sheet'] })
      void queryClient.invalidateQueries({ queryKey: ['results'] })
    },
  })

  const data = sheet.data
  const incomplete = data?.subjects.filter((s) => s.students_complete < s.students_total) ?? []

  return (
    <div className="grid gap-4">
      <PageHeader
        title={data ? `My class · ${data.section.label}` : 'My class'}
        description={`${term.name}: what each subject teacher has entered for your class. Make the report cards when the marks are in, add a remark for each child, then the principal publishes them.`}
        actions={
          data && (
            <Button disabled={make.isPending || data.students.length === 0} onClick={() => make.mutate(data.section.id)}>
              {make.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Wand2 aria-hidden />}
              {data.results_made ? 'Update report cards' : 'Make report cards'}
            </Button>
          )
        }
      />

      {data && data.sections.length > 1 && (
        <Card className="py-4">
          <CardContent>
            <label className="grid max-w-xs gap-1 text-sm">
              Section
              <Select value={String(data.section.id)} onChange={(e) => setParams({ section: e.target.value }, { replace: true })}>
                {data.sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </Select>
            </label>
          </CardContent>
        </Card>
      )}

      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={sheet.error} fallback="Could not load your class." />
      <ErrorAlert error={make.error} fallback="Could not make the report cards." />
      {sheet.isPending && <Skeleton className="h-48" />}

      {data && !data.in_scheme && (
        <ErrorAlert error={new Error(`${term.name} has no exam structure for this class yet. Ask the principal to finish the school setup.`)} />
      )}

      {data && data.subjects.length > 0 && (
        <Card className="py-4">
          <CardContent className="grid gap-3">
            <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {data.subjects.map((s) => {
                const done = s.students_total > 0 && s.students_complete === s.students_total
                return (
                  <li key={s.id} className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-sm">
                    <div className="min-w-0">
                      <div className="truncate font-medium">{s.name}</div>
                      <div className={`truncate text-xs ${s.teacher ? 'text-muted-foreground' : 'text-amber-600'}`}>
                        {s.teacher ?? 'No teacher has chosen this yet'}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5 tabular-nums">
                      {done && <Check className="size-4 text-emerald-600" aria-label="Complete" />}
                      <span className={done ? 'text-emerald-700' : 'text-amber-700'}>
                        {s.students_complete}/{s.students_total}
                      </span>
                    </div>
                  </li>
                )
              })}
            </ul>
            {incomplete.length > 0 && (
              <p className="text-sm text-muted-foreground">
                Still waiting on {incomplete.map((s) => s.name).join(', ')}. A report card made now shows those as
                incomplete. Make them again once the marks are in. Remarks you have written are kept.
              </p>
            )}
          </CardContent>
        </Card>
      )}

      {data && data.in_scheme && data.subjects.length === 0 && (
        <p className="text-sm text-muted-foreground">No subjects are set up for this class yet.</p>
      )}

      {data && data.students.length > 0 && (
        <Card className="py-0">
          <CardContent className="px-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-14 pl-4">Roll</TableHead>
                  <TableHead>Student</TableHead>
                  {data.subjects.map((s) => (
                    <TableHead key={s.id} className="text-right">
                      <div>{s.name}</div>
                      <div className="text-xs font-normal text-muted-foreground">/{Number(data.subject_max)}</div>
                    </TableHead>
                  ))}
                  <TableHead className="text-right">Total</TableHead>
                  <TableHead>Result</TableHead>
                  <TableHead>Remark</TableHead>
                  <TableHead className="pr-4 text-right">Report card</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.students.map((student) => (
                  <StudentRow key={`${student.enrolment_id}:${student.result?.id}:${student.result?.remark}`} student={student} subjects={data.subjects} />
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
      {data && data.students.length === 0 && data.in_scheme && (
        <p className="text-sm text-muted-foreground">No students are enrolled in this section yet.</p>
      )}
    </div>
  )
}

function StudentRow({ student, subjects }: { student: ClassSheetStudent; subjects: ClassSheet['subjects'] }) {
  const queryClient = useQueryClient()
  const result = student.result
  const [remark, setRemark] = useState(result?.remark ?? '')
  const locked = !result || result.status === 'published'
  const dirty = !!result && remark.trim() !== result.remark

  const save = useMutation({
    mutationFn: () => apiFetch(`/class/remark/${result?.id}/`, { method: 'POST', body: { remark } }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['class-sheet'] }),
  })

  return (
    <TableRow>
      <TableCell className="pl-4 tabular-nums">{student.roll_number}</TableCell>
      <TableCell>
        <div className="font-medium">{student.name}</div>
        <div className="font-mono text-xs text-muted-foreground">{student.admission_number}</div>
      </TableCell>
      {subjects.map((s) => (
        <TableCell key={s.id} className="text-right">
          <Cell cell={student.cells[String(s.id)]} />
        </TableCell>
      ))}
      <TableCell className="text-right tabular-nums">
        {result ? (
          <>
            <div>
              {Number(result.total_obtained)}/{Number(result.total_max)}
            </div>
            <div className="text-xs text-muted-foreground">
              {result.percent}% · {result.grade || '—'}
            </div>
          </>
        ) : (
          <span className="text-muted-foreground">—</span>
        )}
      </TableCell>
      <TableCell>
        {result ? (
          <>
            {resultBadge(result)}
            {result.status === 'published' && <span className="ml-1 text-xs text-muted-foreground">published</span>}
          </>
        ) : (
          <span className="text-xs text-muted-foreground">Not made yet</span>
        )}
      </TableCell>
      <TableCell>
        <div className="flex items-center gap-1">
          <Input
            aria-label={`Remark for ${student.name}`}
            value={remark}
            maxLength={300}
            disabled={locked}
            onChange={(e) => setRemark(e.target.value)}
            placeholder={result ? 'e.g. Good progress' : 'Make the report card first'}
            className="w-52"
          />
          <Button
            size="sm"
            variant={dirty ? 'default' : 'ghost'}
            disabled={!dirty || save.isPending}
            onClick={() => save.mutate()}
            aria-label={`Save remark for ${student.name}`}
          >
            <Save aria-hidden />
          </Button>
        </div>
        {save.error && <div className="mt-1 text-xs text-destructive">{(save.error as Error).message}</div>}
      </TableCell>
      <TableCell className="pr-4 text-right">
        {result ? (
          <Link
            to={`/print/report-card/${result.id}`}
            className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
          >
            <FileText className="size-3.5" aria-hidden /> View
          </Link>
        ) : (
          <span className="text-muted-foreground">—</span>
        )}
      </TableCell>
    </TableRow>
  )
}
