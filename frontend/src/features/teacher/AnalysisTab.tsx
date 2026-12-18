import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Upload } from 'lucide-react'

import { ErrorAlert, PageHeader, SuccessAlert, Textarea, ToneBadge } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Dropzone } from '@/components/ui/dropzone'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { AnalysisResultView } from '@/features/analysis/AnalysisResultView'
import { ApiError, apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type { AnalysisReview, AnalysisStatus, BatchDetail, BatchRow } from '@/types/college'
import { rollFromName } from './rollFromName'

interface Setup {
  results: BatchRow[]
  unavailable: string | null
  roster: { roll_no: number; name: string }[]
  max_file_mb: number
  last: { syllabus: string; instructions: string }
}

const TONE: Record<AnalysisStatus, 'good' | 'bad' | 'info' | 'neutral'> = {
  queued: 'info',
  running: 'info',
  done: 'neutral',
  failed: 'bad',
  cancelled: 'neutral',
  released: 'good',
}
const LABEL: Record<AnalysisStatus, string> = {
  queued: 'Queued',
  running: 'Reading',
  done: 'To review',
  failed: 'Failed',
  cancelled: 'Cancelled',
  released: 'Released',
}

/** "07.pdf" is roll number 7; anything else is left for the teacher to fill. */
/** `marking` is copy checking: marks to approve. `feedback` is advice for the student. */
type Kind = 'feedback' | 'marking'

export function AnalysisTab({ paperId, kind = 'feedback' }: { paperId: number; kind?: Kind }) {
  const marking = kind === 'marking'
  const setup = useQuery({
    queryKey: ['analysis-batches', paperId, kind],
    queryFn: ({ signal }) =>
      apiFetch<Setup>(`/papers/${paperId}/analysis-batches/`, { query: { kind }, signal }),
  })
  const [chosen, setChosen] = useState<number | null>(null)
  const selected = chosen ?? setup.data?.results[0]?.id ?? null

  return (
    <div className="grid gap-4">
      <PageHeader
        title={marking ? 'Copy checking' : 'AI analysis'}
        description={
          marking
            ? 'Upload the question paper and answer sheets, check the suggested marks and approve them.'
            : 'Upload the question paper and answer sheets, check what the model found, then release it to students.'
        }
      />
      <ErrorAlert error={setup.error} fallback="Could not load this paper." />
      {setup.isPending && <Skeleton className="h-64 rounded-xl" />}
      {setup.data && (
        <>
          {setup.data.unavailable ? (
            <Alert>
              <AlertDescription className="text-foreground">{setup.data.unavailable}</AlertDescription>
            </Alert>
          ) : (
            <UploadForm paperId={paperId} kind={kind} setup={setup.data} onStarted={setChosen} />
          )}
          {setup.data.results.length > 1 && (
            <div className="flex flex-wrap gap-2">
              {setup.data.results.map((batch) => (
                <Button
                  key={batch.id}
                  size="sm"
                  variant={batch.id === selected ? 'secondary' : 'ghost'}
                  onClick={() => setChosen(batch.id)}
                >
                  {formatDateTime(batch.created_at)}
                </Button>
              ))}
            </div>
          )}
          {selected && <Batch key={selected} id={selected} paperId={paperId} marking={marking} />}
          {!marking && setup.data.results.length > 0 && <Summary paperId={paperId} />}
        </>
      )}
    </div>
  )
}

function UploadForm({
  paperId,
  kind,
  setup,
  onStarted,
}: {
  paperId: number
  kind: Kind
  setup: Setup
  onStarted: (id: number) => void
}) {
  const queryClient = useQueryClient()
  const [question, setQuestion] = useState<File[]>([])
  const [sheets, setSheets] = useState<File[]>([])
  const [syllabus, setSyllabus] = useState(setup.last.syllabus)
  const [instructions, setInstructions] = useState(setup.last.instructions)
  // Keyed by the file itself, so removing one row cannot shift another's number.
  const [typed, setTyped] = useState(() => new Map<File, string>())
  const rollOf = (file: File) => typed.get(file) ?? rollFromName(file.name)
  // What was read from each file, as the teacher has corrected it.
  const [texts, setTexts] = useState(() => new Map<File, string>())
  const chosen = [...question, ...sheets]
  const unread = chosen.filter((file) => !texts.has(file))
  const names = new Map(setup.roster.map((r) => [String(r.roll_no), r.name]))
  const ready = question.length === 1 && sheets.length > 0 && sheets.every((f) => names.has(rollOf(f)))

  const submit = useMutation({
    mutationFn: () => {
      const form = new FormData()
      form.set('kind', kind)
      form.set('question_text', question[0] ? (texts.get(question[0]) ?? '') : '')
      for (const file of sheets) form.append('sheet_texts', texts.get(file) ?? '')
      form.set('syllabus', syllabus)
      form.set('instructions', instructions)
      for (const file of question) form.set('question_paper', file)
      for (const file of sheets) {
        form.append('answer_sheets', file)
        form.append('roll_numbers', rollOf(file))
      }
      return apiFetch<BatchDetail>(`/papers/${paperId}/analysis-batches/`, { method: 'POST', body: form })
    },
    onSuccess: (batch) => {
      setQuestion([])
      setSheets([])
      setTexts(new Map())
      onStarted(batch.id)
      void queryClient.invalidateQueries({ queryKey: ['analysis-batches', paperId] })
    },
  })
  const extract = useMutation({
    mutationFn: async (files: File[]) => {
      const form = new FormData()
      for (const file of files) form.append('files', file)
      const { results } = await apiFetch<{ results: { text: string }[] }>(`/papers/${paperId}/extract-text/`, {
        method: 'POST',
        body: form,
      })
      return files.map((file, i) => [file, results[i]?.text ?? ''] as const)
    },
    onSuccess: (read) => setTexts((current) => new Map([...current, ...read])),
  })
  const rowErrors = submit.error instanceof ApiError ? submit.error.rowErrors : []

  return (
    <Card>
      <CardHeader>
        <CardTitle>New batch</CardTitle>
        <CardDescription>
          PDF, PNG or JPEG, up to {setup.max_file_mb} MB each. One file per student; name it with the roll number
          (for example 7.pdf).
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <ErrorAlert error={submit.error} fallback="Could not upload the files." />
        {rowErrors.length > 0 && (
          <ul className="list-disc pl-5 text-sm text-destructive">
            {rowErrors.map((e) => (
              <li key={e.row}>{e.message}</li>
            ))}
          </ul>
        )}
        <div className={kind === 'marking' ? 'grid gap-4 sm:grid-cols-2' : 'hidden'}>
          <div className="grid content-start gap-1.5">
            <Label htmlFor="syllabus">Syllabus for this paper</Label>
            <Textarea
              id="syllabus"
              rows={4}
              maxLength={4000}
              placeholder="Unit 1: Arrays, stacks, queues. Unit 2: Linked lists."
              value={syllabus}
              onChange={(e) => setSyllabus(e.target.value)}
            />
          </div>
          <div className="grid content-start gap-1.5">
            <Label htmlFor="instructions">How to check</Label>
            <Textarea
              id="instructions"
              rows={4}
              maxLength={2000}
              placeholder="Definition 1 mark, explanation 2, diagram 1. Do not cut marks for spelling."
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
            />
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Dropzone label="Question paper" hint="One file for the whole section" files={question} onChange={setQuestion} />
          <Dropzone
            label="Answer sheets"
            hint="Drag all of them here"
            files={sheets}
            onChange={setSheets}
            maxFiles={setup.roster.length || 1}
          />
        </div>
        {sheets.length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>File</TableHead>
                <TableHead>Roll number</TableHead>
                <TableHead>Student</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sheets.map((file, i) => (
                <TableRow key={`${file.name}-${file.size}-${i}`}>
                  <TableCell className="max-w-48 truncate">{file.name}</TableCell>
                  <TableCell>
                    <Input
                      aria-label={`Roll number for ${file.name}`}
                      inputMode="numeric"
                      className="w-24"
                      value={rollOf(file)}
                      onChange={(e) => setTyped(new Map(typed).set(file, e.target.value.trim()))}
                    />
                  </TableCell>
                  <TableCell className={names.has(rollOf(file)) ? '' : 'text-destructive'}>
                    {names.get(rollOf(file)) ?? 'No student with this roll number'}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {chosen.some((file) => texts.has(file)) && (
          <div className="grid gap-2">
            <p className="text-sm text-muted-foreground">
              Correct anything that was read wrongly. This text is what gets checked.
            </p>
            {chosen
              .filter((file) => texts.has(file))
              .map((file, i) => (
                <details key={`${file.name}-${i}`} className="rounded-xl border p-3">
                  <summary className="cursor-pointer">
                    {file === question[0] ? 'Question paper' : 'Answer sheet'}{' '}
                    <span className="text-muted-foreground">· {file.name}</span>
                  </summary>
                  <Textarea
                    aria-label={`Text read from ${file.name}`}
                    className="mt-3"
                    rows={10}
                    maxLength={20000}
                    value={texts.get(file)}
                    onChange={(e) => setTexts(new Map(texts).set(file, e.target.value))}
                  />
                  {!texts.get(file)?.trim() && (
                    <p className="text-sm text-muted-foreground">Nothing here, so the file itself will be read.</p>
                  )}
                </details>
              ))}
          </div>
        )}
        <ErrorAlert error={extract.error} fallback="Could not read the files." />
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            disabled={unread.length === 0 || extract.isPending}
            onClick={() => extract.mutate(unread)}
          >
            {extract.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Extract text
          </Button>
          <Button disabled={!ready || submit.isPending || extract.isPending} onClick={() => submit.mutate()}>
            {submit.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
            {kind === 'marking' ? 'Check' : 'Analyse'} {sheets.length || ''}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}

function Batch({ id, paperId, marking }: { id: number; paperId: number; marking: boolean }) {
  const queryClient = useQueryClient()
  const [reviewing, setReviewing] = useState<number | null>(null)
  const batch = useQuery({
    queryKey: ['analysis-batch', id],
    queryFn: ({ signal }) => apiFetch<BatchDetail>(`/analysis-batches/${id}/`, { signal }),
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 3000 : false),
  })
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['analysis-batch', id] })
    void queryClient.invalidateQueries({ queryKey: ['analysis-summary', paperId] })
  }
  const release = useMutation({
    mutationFn: () => apiFetch<{ released: number }>(`/analysis-batches/${id}/release/`, { method: 'POST' }),
    onSettled: refresh,
  })
  const cancel = useMutation({
    mutationFn: () => apiFetch(`/analysis-batches/${id}/cancel/`, { method: 'POST' }),
    onSettled: refresh,
  })
  const b = batch.data
  if (!b) return batch.isPending ? <Skeleton className="h-40" /> : <ErrorAlert error={batch.error} />
  const toReview = b.items.filter((i) => i.status === 'done').length

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          {b.done} of {b.total} read{b.failed > 0 && `, ${b.failed} failed`}
        </CardTitle>
        <CardDescription aria-live="polite">
          {b.status === 'running' ? 'Working… this page updates by itself.' : formatDateTime(b.created_at)}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <ErrorAlert error={release.error ?? cancel.error} />
        {release.data && <SuccessAlert>Released to {release.data.released} student(s).</SuccessAlert>}
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Roll</TableHead>
              <TableHead>Student</TableHead>
              <TableHead>Status</TableHead>
              {marking && <TableHead>Approved marks</TableHead>}
              <TableHead className="text-right">{marking ? 'Copy' : 'Feedback'}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {b.items.map((item) => (
              <TableRow key={item.id}>
                <TableCell>{item.roll_no ?? '—'}</TableCell>
                <TableCell>{item.student}</TableCell>
                <TableCell>
                  <ToneBadge tone={TONE[item.status]}>
                    {marking && item.status === 'done' ? 'Checked' : LABEL[item.status]}
                  </ToneBadge>
                  {item.error && <div className="text-xs text-destructive">{item.error}</div>}
                </TableCell>
                {marking && (
                  <TableCell className="tabular-nums">
                    {item.marks_approved ? Number(item.marks_approved) : '—'}
                  </TableCell>
                )}
                <TableCell className="text-right">
                  {(item.status === 'done' || item.status === 'released' || item.status === 'failed') && (
                    <Button size="sm" variant="outline" onClick={() => setReviewing(item.id)}>
                      {item.status === 'failed'
                        ? 'See upload'
                        : marking
                          ? item.marks_approved
                            ? 'View'
                            : 'Check'
                          : item.status === 'done'
                            ? 'Review'
                            : 'View'}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <div className="flex flex-wrap gap-2">
          {!marking && toReview > 0 && (
            <Button
              disabled={release.isPending}
              onClick={() => {
                if (window.confirm(`Release ${toReview} result(s) to students without further edits?`))
                  release.mutate()
              }}
            >
              Release {toReview}
            </Button>
          )}
          {b.status === 'running' && (
            <Button variant="outline" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
              Cancel
            </Button>
          )}
        </div>
        {reviewing && (
          <Review
            id={reviewing}
            marking={marking}
            onClose={() => {
              setReviewing(null)
              refresh()
            }}
          />
        )}
      </CardContent>
    </Card>
  )
}

function Review({ id, marking, onClose }: { id: number; marking: boolean; onClose: () => void }) {
  const detail = useQuery({
    queryKey: ['analysis', id],
    queryFn: ({ signal }) => apiFetch<AnalysisReview>(`/analyses/${id}/`, { signal }),
    gcTime: 0,
  })
  const data = detail.data
  return (
    <Dialog
      open
      onClose={onClose}
      title={data ? `${data.student} · ${data.exam_name}` : 'Loading…'}
      side
      wide={marking}
    >
      <ErrorAlert error={detail.error} />
      {detail.isPending && <Skeleton className="h-64" />}
      {data && <Uploaded analysis={data} withSheet={!marking || !data.result_json} />}
      {data?.result_json &&
        (marking ? (
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <SheetView id={data.id} mime={data.sheet_mime} />
            <MarksForm analysis={data} />
          </div>
        ) : (
          <ReviewForm analysis={data} onReleased={onClose} />
        ))}
    </Dialog>
  )
}

function SheetView({ id, mime }: { id: number; mime: string | null }) {
  return (
    <div className="lg:sticky lg:top-0">
      <FileView id={id} kind="answer_sheet" mime={mime} />
    </div>
  )
}

const FILE_LABEL = { question_paper: 'Question paper', answer_sheet: 'Answer sheet' }

function FileView({ id, kind, mime }: { id: number; kind: keyof typeof FILE_LABEL; mime: string | null }) {
  const source = `/api/analyses/${id}/sheet/?kind=${kind}`
  const label = FILE_LABEL[kind]
  if (!mime) return <p className="text-sm text-muted-foreground">{label}: the file is no longer stored.</p>
  return mime === 'application/pdf' ? (
    <iframe title={label} src={source} className="h-[75svh] w-full rounded-xl border" />
  ) : (
    <img alt={label} src={source} className="w-full rounded-xl border" />
  )
}

/** What the teacher sent, and the text that was read from it. */
function Uploaded({ analysis, withSheet }: { analysis: AnalysisReview; withSheet: boolean }) {
  return (
    <div className="grid gap-2">
      <h3 className="font-medium">What you uploaded</h3>
      {analysis.uploads.map((upload) => (
        <details key={upload.kind} className="rounded-xl border p-3">
          <summary className="cursor-pointer">
            {FILE_LABEL[upload.kind]} <span className="text-muted-foreground">· {upload.name}</span>
          </summary>
          <div className="mt-3 grid gap-3">
            {(withSheet || upload.kind === 'question_paper') && (
              <FileView id={analysis.id} kind={upload.kind} mime={upload.mime} />
            )}
            <div className="grid gap-1">
              <span className="text-sm font-medium">
                {upload.reviewed ? 'Text you checked before sending' : 'Text read from it (OCR)'}
              </span>
              <p className="max-h-80 overflow-y-auto rounded-lg bg-muted px-3 py-2 text-sm whitespace-pre-wrap">
                {upload.text || 'No text is stored for this file.'}
              </p>
            </div>
          </div>
        </details>
      ))}
      {(analysis.syllabus || analysis.instructions) && (
        <details className="rounded-xl border p-3">
          <summary className="cursor-pointer">Your syllabus and checking instructions</summary>
          <div className="mt-3 grid gap-2 text-sm whitespace-pre-wrap">
            {analysis.syllabus && <p>{analysis.syllabus}</p>}
            {analysis.instructions && <p>{analysis.instructions}</p>}
          </div>
        </details>
      )}
    </div>
  )
}

/** The model's marks, question by question, for the teacher to correct and approve. */
function MarksForm({ analysis }: { analysis: AnalysisReview }) {
  const queryClient = useQueryClient()
  const questions = analysis.result_json?.questions ?? []
  const [marks, setMarks] = useState(() => questions.map((q) => String(q.awarded ?? q.est_marks ?? '')))
  const [reason, setReason] = useState('')
  const total = marks.reduce((sum, value) => sum + (Number(value) || 0), 0)
  const current = analysis.current_mark
  const changes = current !== null && Number(current) !== total
  const over = total > Number(analysis.exam_max)
  const filled = marks.every((value) => value.trim() !== '' && !Number.isNaN(Number(value)))

  const approve = useMutation({
    mutationFn: () =>
      apiFetch<AnalysisReview>(`/analyses/${analysis.id}/marks/`, {
        method: 'POST',
        body: { marks, reason },
      }),
    onSuccess: (saved) => {
      queryClient.setQueryData(['analysis', analysis.id], saved)
      void queryClient.invalidateQueries({ queryKey: ['analysis-batch', analysis.batch_id] })
    },
  })

  return (
    <div className="grid gap-3">
      {questions.map((q, i) => (
        <fieldset key={i} className="grid min-w-0 gap-1.5 rounded-lg border p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">
              Q{q.no}. {q.topic}
            </span>
            {q.unsure && <ToneBadge tone="warn">Check yourself</ToneBadge>}
            <span className="ml-auto flex items-center gap-1.5">
              <Input
                aria-label={`Marks for question ${q.no}`}
                inputMode="decimal"
                className="w-20"
                value={marks[i]}
                onChange={(e) => setMarks(marks.map((m, j) => (j === i ? e.target.value : m)))}
              />
              <span className="text-sm text-muted-foreground">/ {q.max_marks ?? '?'}</span>
            </span>
          </div>
          {q.question && <p className="text-sm">{q.question}</p>}
          {q.answer !== undefined && (
            <p className="max-h-32 overflow-y-auto rounded-lg bg-muted px-3 py-2 text-sm whitespace-pre-wrap">
              {q.answer || 'No answer found on the sheet.'}
            </p>
          )}
          <p className="text-xs text-muted-foreground">
            AI: {q.est_marks ?? 'could not decide'}
            {q.issue && ` · ${q.issue}`}
          </p>
        </fieldset>
      ))}
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-lg font-semibold tabular-nums">
          Total {Math.round(total * 100) / 100} / {Number(analysis.exam_max)}
        </span>
        {current !== null && (
          <span className="text-sm text-muted-foreground">
            Marks register now: {current === 'AB' ? 'Absent' : Number(current)}
          </span>
        )}
      </div>
      {over && (
        <p className="text-sm text-destructive">The total is more than this exam is out of.</p>
      )}
      {changes && (
        <div className="grid gap-1.5">
          <Label htmlFor="marks-reason">Reason for changing the entered mark</Label>
          <Input id="marks-reason" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
      )}
      <ErrorAlert error={approve.error} fallback="Could not save the marks." />
      {approve.isSuccess && <SuccessAlert>Marks saved.</SuccessAlert>}
      <Button
        className="w-fit"
        disabled={!filled || over || approve.isPending || (changes && reason.trim().length < 5)}
        onClick={() => approve.mutate()}
      >
        {approve.isPending && <Loader2 className="animate-spin" aria-hidden />}
        Approve and save marks
      </Button>
    </div>
  )
}

function ReviewForm({ analysis, onReleased }: { analysis: AnalysisReview; onReleased: () => void }) {
  const result = analysis.result_json
  const [areas, setAreas] = useState(result?.improvement_areas ?? [])
  const [note, setNote] = useState(analysis.teacher_note)
  const editable = analysis.status === 'done'
  const save = () =>
    apiFetch<AnalysisReview>(`/analyses/${analysis.id}/`, {
      method: 'PATCH',
      body: { improvement_areas: areas, teacher_note: note },
    })
  const saving = useMutation({ mutationFn: save })
  const releasing = useMutation({
    mutationFn: async () => {
      await save()
      await apiFetch(`/analyses/${analysis.id}/release/`, { method: 'POST' })
    },
    onSuccess: onReleased,
  })
  const change = (index: number, key: 'topic' | 'why' | 'what_to_practice', value: string) =>
    setAreas(areas.map((area, i) => (i === index ? { ...area, [key]: value } : area)))

  if (!result) return null
  return (
    <div className="grid gap-4">
      {editable ? (
        <>
          <p className="text-sm text-muted-foreground">
            Edit anything that is wrong before the student sees it.
          </p>
          {areas.map((area, i) => (
            <fieldset key={i} className="grid gap-2 rounded-lg border p-3">
              <Input aria-label="Topic" value={area.topic} onChange={(e) => change(i, 'topic', e.target.value)} />
              <Textarea aria-label="Why" value={area.why} onChange={(e) => change(i, 'why', e.target.value)} />
              <Textarea
                aria-label="What to practise"
                value={area.what_to_practice}
                onChange={(e) => change(i, 'what_to_practice', e.target.value)}
              />
              <Button size="sm" variant="ghost" className="w-fit" onClick={() => setAreas(areas.filter((_, j) => j !== i))}>
                Remove this point
              </Button>
            </fieldset>
          ))}
          <div className="grid gap-1.5">
            <Label htmlFor="teacher-note">Note to the student (optional)</Label>
            <Textarea id="teacher-note" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <ErrorAlert error={saving.error ?? releasing.error} />
          {saving.isSuccess && <SuccessAlert>Saved.</SuccessAlert>}
          <div className="flex flex-wrap gap-2">
            <Button disabled={releasing.isPending} onClick={() => releasing.mutate()}>
              Release to student
            </Button>
            <Button variant="outline" disabled={saving.isPending} onClick={() => saving.mutate()}>
              Save only
            </Button>
          </div>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">Released: the student can see this.</p>
      )}
      <AnalysisResultView result={{ ...result, improvement_areas: areas }} />
    </div>
  )
}

function Summary({ paperId }: { paperId: number }) {
  const summary = useQuery({
    queryKey: ['analysis-summary', paperId],
    queryFn: ({ signal }) =>
      apiFetch<{ analysed: number; topics: { topic: string; students: number }[] }>(
        `/papers/${paperId}/analysis-summary/`,
        { signal },
      ),
    refetchInterval: 10_000,
  })
  const data = summary.data
  if (!data || data.analysed === 0) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle>What the section found hard</CardTitle>
        <CardDescription>Students with each weak topic, out of {data.analysed} analysed.</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="grid gap-2.5">
          {data.topics.map((t) => (
            <li key={t.topic} className="grid gap-1">
              <div className="flex justify-between gap-2 text-sm">
                <span className="truncate">{t.topic}</span>
                <span className="text-muted-foreground tabular-nums">
                  {t.students} of {data.analysed}
                </span>
              </div>
              <progress
                className="h-2 w-full accent-primary"
                max={data.analysed}
                value={t.students}
                aria-label={t.topic}
              />
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}
