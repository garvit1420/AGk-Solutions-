import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, FileText, Loader2, Save, Wand2 } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader, Select, SuccessAlert, ToneBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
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
  const { attendance } = useCurrentUser().features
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
      setNotice(`Grade cards made for ${r.computed} students. Open any one to check it.`)
      void queryClient.invalidateQueries({ queryKey: ['class-sheet'] })
      void queryClient.invalidateQueries({ queryKey: ['results'] })
    },
  })

  const data = sheet.data
  const incomplete = data?.subjects.filter((s) => s.students_complete < s.students_total) ?? []

  return (
    <div className="grid gap-4">
      <PageHeader
        title={data ? `My section · ${data.section.label}` : 'My section'}
        description={`${term.name}: what each subject teacher has entered for your section. Make the grade cards when the marks are in, add a remark for each student, then the principal publishes them.`}
        actions={
          data && (
            <Button disabled={make.isPending || data.students.length === 0} onClick={() => make.mutate(data.section.id)}>
              {make.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Wand2 aria-hidden />}
              {data.results_made ? 'Update grade cards' : 'Make grade cards'}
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
      <ErrorAlert error={sheet.error} fallback="Could not load your section." />
      <ErrorAlert error={make.error} fallback="Could not make the grade cards." />
      {sheet.isPending && <Skeleton className="h-48" />}

      {data && !data.in_scheme && (
        <ErrorAlert error={new Error(`${term.name} has no exam structure for this section yet. Ask the principal to finish the college setup.`)} />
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
                Still waiting on {incomplete.map((s) => s.name).join(', ')}. A grade card made now shows those as
                incomplete. Make them again once the marks are in. Remarks you have written are kept.
              </p>
            )}
          </CardContent>
        </Card>
      )}

      {data && data.in_scheme && data.subjects.length === 0 && (
        <p className="text-sm text-muted-foreground">No subjects are set up for this section yet.</p>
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
                  {attendance && <TableHead>Attendance</TableHead>}
                  <TableHead>Result</TableHead>
                  <TableHead>Remark</TableHead>
                  <TableHead className="pr-4 text-right">Grade card</TableHead>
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
  const { attendance } = useCurrentUser().features
  const queryClient = useQueryClient()
  const result = student.result
  const [remark, setRemark] = useState(result?.remark ?? '')
  const [attOpen, setAttOpen] = useState(false)
  const [attDays, setAttDays] = useState('')
  const [attWorking, setAttWorking] = useState('24')
  const [attMonth, setAttMonth] = useState(() => String(new Date().getMonth() + 1))
  const [attYear, setAttYear] = useState(() => String(new Date().getFullYear()))
  const locked = !result || result.status === 'published'
  const dirty = !!result && remark.trim() !== result.remark

  const save = useMutation({
    mutationFn: () => apiFetch(`/class/remark/${result?.id}/`, { method: 'POST', body: { remark } }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['class-sheet'] }),
  })

  const saveAtt = useMutation({
    mutationFn: () =>
      apiFetch(`/class/attendance/${student.enrolment_id}/`, {
        method: 'POST',
        body: {
          month: Number(attMonth),
          year: Number(attYear),
          working_days: Number(attWorking),
          days_present: Number(attDays),
        },
      }),
    onSuccess: () => {
      setAttOpen(false)
      void queryClient.invalidateQueries({ queryKey: ['class-sheet'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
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
      {attendance && (
        <TableCell className="whitespace-nowrap">
          <button
            type="button"
            onClick={() => {
              saveAtt.reset()
              setAttOpen(true)
            }}
            className="text-left text-xs tabular-nums hover:underline"
            title="Click to record or update monthly attendance"
          >
            {student.attendance_percent ? (
              <span>
                {student.attendance_percent}%{' '}
                <span className="text-muted-foreground">
                  ({student.days_present}/{student.working_days})
                </span>
              </span>
            ) : (
              <span className="font-medium text-primary">+ Add</span>
            )}
          </button>

          {attOpen && (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
              role="dialog"
              aria-modal="true"
              aria-label={`Attendance for ${student.name}`}
              onClick={() => setAttOpen(false)}
            >
              <Card className="w-full max-w-sm shadow-lg" onClick={(e) => e.stopPropagation()}>
                <CardHeader>
                  <CardTitle>Monthly attendance</CardTitle>
                  <CardDescription>
                    {student.name} · {student.admission_number}
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form
                    className="grid gap-4"
                    onSubmit={(e) => {
                      e.preventDefault()
                      saveAtt.mutate()
                    }}
                  >
                    <ErrorAlert error={saveAtt.error} fallback="Could not save attendance." />
                    <div className="grid grid-cols-2 gap-3">
                      <div className="grid gap-1.5">
                        <Label htmlFor={`att-month-${student.enrolment_id}`}>Month (1–12)</Label>
                        <Input
                          id={`att-month-${student.enrolment_id}`}
                          type="number"
                          min={1}
                          max={12}
                          required
                          value={attMonth}
                          onChange={(e) => setAttMonth(e.target.value)}
                        />
                      </div>
                      <div className="grid gap-1.5">
                        <Label htmlFor={`att-year-${student.enrolment_id}`}>Year</Label>
                        <Input
                          id={`att-year-${student.enrolment_id}`}
                          type="number"
                          min={2000}
                          max={2100}
                          required
                          value={attYear}
                          onChange={(e) => setAttYear(e.target.value)}
                        />
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div className="grid gap-1.5">
                        <Label htmlFor={`att-days-${student.enrolment_id}`}>Days present</Label>
                        <Input
                          id={`att-days-${student.enrolment_id}`}
                          type="number"
                          min={0}
                          max={31}
                          required
                          placeholder="e.g. 22"
                          value={attDays}
                          onChange={(e) => setAttDays(e.target.value)}
                        />
                      </div>
                      <div className="grid gap-1.5">
                        <Label htmlFor={`att-working-${student.enrolment_id}`}>Working days</Label>
                        <Input
                          id={`att-working-${student.enrolment_id}`}
                          type="number"
                          min={1}
                          max={31}
                          required
                          value={attWorking}
                          onChange={(e) => setAttWorking(e.target.value)}
                        />
                      </div>
                    </div>
                    <div className="flex justify-end gap-2 pt-1">
                      <Button type="button" variant="outline" onClick={() => setAttOpen(false)}>
                        Cancel
                      </Button>
                      <Button type="submit" disabled={saveAtt.isPending || attDays === '' || attWorking === ''}>
                        {saveAtt.isPending ? 'Saving…' : 'Save attendance'}
                      </Button>
                    </div>
                  </form>
                </CardContent>
              </Card>
            </div>
          )}
        </TableCell>
      )}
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
            placeholder={result ? 'e.g. Good progress' : 'Make the grade card first'}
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
