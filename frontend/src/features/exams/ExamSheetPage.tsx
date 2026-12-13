import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Download, Lock, Save, Upload } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { ErrorAlert, PageHeader, Select, SuccessAlert, ToneBadge } from '@/components/common'
import { UploadBox } from '@/components/UploadBox'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { apiFetch } from '@/lib/api'
import type { ExamSheet, Presence, SheetRow, UploadResponse } from '@/types/api'

const PRESENCE_LABEL: Record<Presence, string> = {
  present: 'Present',
  absent: 'Absent',
  exempted: 'Exempted',
  not_eligible: 'Not eligible',
}

export function ExamSheetPage() {
  const { attendance } = useCurrentUser().features
  const { examId } = useParams()
  const queryClient = useQueryClient()
  const [notice, setNotice] = useState<string | null>(null)

  const sheet = useQuery({
    queryKey: ['exam-sheet', examId],
    queryFn: ({ signal }) => apiFetch<ExamSheet>(`/exams/${examId}/sheet/`, { signal }),
  })

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['exam-sheet', examId] })
    void queryClient.invalidateQueries({ queryKey: ['exams'] })
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
  }

  if (sheet.isPending) return <Skeleton className="h-96" />
  if (sheet.isError) return <ErrorAlert error={sheet.error} fallback="Could not load this exam." />

  const { exam, rows } = sheet.data
  const editable = exam.can_edit && !exam.locked
  const filled = rows.filter((r) => r.presence).length

  return (
    <div className="grid gap-4">
      <Link to="/exams" className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> All exams
      </Link>
      <PageHeader
        title={`${exam.subject} · ${exam.section}`}
        description={`${exam.term} · ${exam.component} · maximum ${Number(exam.max_marks)} marks · ${filled}/${rows.length} students recorded`}
        actions={
          <a
            href={`/api/exams/${exam.id}/template/`}
            className={buttonVariants({ variant: 'outline' })}
            download
          >
            <Download aria-hidden /> Download Excel template
          </a>
        }
      />

      {exam.locked && (
        <Alert>
          <Lock aria-hidden />
          <AlertDescription>Results for this term are published, so these marks are locked.</AlertDescription>
        </Alert>
      )}
      {!exam.can_edit && !exam.locked && (
        <Alert>
          <Lock aria-hidden />
          <AlertDescription>
            You can view this paper, but only its subject teacher, the class coordinator or an admin can change it.
          </AlertDescription>
        </Alert>
      )}
      {notice && <SuccessAlert>{notice}</SuccessAlert>}

      {editable && (
        <Card className="py-4">
          <CardContent>
            <UploadBox
              label="Upload filled sheet"
              hint="Fill in the template. A sheet with any invalid row is rejected whole, so nothing is half-imported."
              icon={Upload}
              upload={(file) => {
                const form = new FormData()
                form.append('file', file)
                return apiFetch<UploadResponse>(`/exams/${exam.id}/upload/`, { method: 'POST', body: form })
              }}
              onSuccess={(r) => {
                setNotice(
                  `Imported ${r.rows_imported} rows. Run the discrepancy check to verify them.`,
                )
                refresh()
              }}
            />
          </CardContent>
        </Card>
      )}

      <Card className="py-0">
        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-16 pl-4">Roll</TableHead>
                <TableHead>Student</TableHead>
                {attendance && <TableHead>Attendance</TableHead>}
                <TableHead>Marks</TableHead>
                <TableHead className="pr-4 text-right">{editable ? 'Save' : ''}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <SheetTableRow
                  // Keyed on the saved values so the row's edit state resets
                  // whenever fresh data arrives (after an upload or a save).
                  key={`${row.enrolment_id}:${row.presence}:${marksText(row)}`}
                  row={row}
                  examId={exam.id}
                  maxMarks={Number(exam.max_marks)}
                  editable={editable}
                  onSaved={(message) => {
                    setNotice(message)
                    refresh()
                  }}
                />
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}

function marksText(row: SheetRow) {
  if (row.is_absent) return 'AB'
  return row.marks_obtained === null ? '' : String(Number(row.marks_obtained))
}

function SheetTableRow({
  row,
  examId,
  maxMarks,
  editable,
  onSaved,
}: {
  row: SheetRow
  examId: number
  maxMarks: number
  editable: boolean
  onSaved: (message: string) => void
}) {
  const { attendance } = useCurrentUser().features
  const [presence, setPresence] = useState<Presence>(row.presence ?? 'present')
  const [marks, setMarks] = useState(marksText(row))
  const dirty = presence !== (row.presence ?? 'present') || marks !== marksText(row) || !row.presence

  const save = useMutation({
    mutationFn: () =>
      apiFetch(`/exams/${examId}/record/`, {
        method: 'POST',
        body: { enrolment: row.enrolment_id, presence, marks: marks.trim() },
      }),
    onSuccess: () => onSaved(`Saved Roll ${row.roll_number} (${row.student_name}).`),
  })

  const numeric = Number(marks)
  const outOfRange = marks.trim() !== '' && marks.trim().toUpperCase() !== 'AB' && (Number.isNaN(numeric) || numeric < 0 || numeric > maxMarks)

  return (
    <TableRow>
      <TableCell className="pl-4 tabular-nums">{row.roll_number}</TableCell>
      <TableCell>
        <div className="font-medium">{row.student_name}</div>
        <div className="font-mono text-xs text-muted-foreground">{row.admission_number}</div>
      </TableCell>
      {attendance && (
        <TableCell>
          {editable ? (
            <Select
              aria-label={`Attendance for roll ${row.roll_number}`}
              value={presence}
              onChange={(e) => setPresence(e.target.value as Presence)}
            >
              {Object.entries(PRESENCE_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          ) : row.presence ? (
            PRESENCE_LABEL[row.presence]
          ) : (
            <ToneBadge tone="warn">Not recorded</ToneBadge>
          )}
        </TableCell>
      )}
      <TableCell>
        {editable ? (
          <div className="grid gap-1">
            <Input
              aria-label={`Marks for roll ${row.roll_number}`}
              value={marks}
              onChange={(e) => setMarks(e.target.value)}
              placeholder="e.g. 56 or AB"
              className={`w-28 tabular-nums ${outOfRange ? 'border-amber-500' : ''}`}
            />
            {outOfRange && <span className="text-xs text-amber-600">Outside 0–{maxMarks}</span>}
            {save.error && <span className="text-xs text-destructive">{(save.error as Error).message}</span>}
          </div>
        ) : (
          <span className="tabular-nums">{marksText(row) || '—'}</span>
        )}
      </TableCell>
      <TableCell className="pr-4 text-right">
        {editable && (
          <Button size="sm" variant={dirty ? 'default' : 'ghost'} disabled={!dirty || save.isPending} onClick={() => save.mutate()}>
            <Save aria-hidden /> Save
          </Button>
        )}
      </TableCell>
    </TableRow>
  )
}
