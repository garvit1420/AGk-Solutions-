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

interface Setup {
  results: BatchRow[]
  unavailable: string | null
  roster: { roll_no: number; name: string }[]
  max_file_mb: number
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
const rollFromName = (name: string) => {
  const stem = name.replace(/\.[^.]+$/, '')
  return /^\d+$/.test(stem) ? String(Number(stem)) : ''
}

export function AnalysisTab({ paperId }: { paperId: number }) {
  const setup = useQuery({
    queryKey: ['analysis-batches', paperId],
    queryFn: ({ signal }) => apiFetch<Setup>(`/papers/${paperId}/analysis-batches/`, { signal }),
  })
  const [chosen, setChosen] = useState<number | null>(null)
  const selected = chosen ?? setup.data?.results[0]?.id ?? null

  return (
    <div className="grid gap-4">
      <PageHeader
        title="AI analysis"
        description="Upload the question paper and answer sheets, check what the model found, then release it to students."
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
            <UploadForm paperId={paperId} setup={setup.data} onStarted={setChosen} />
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
          {selected && <Batch key={selected} id={selected} paperId={paperId} />}
          {setup.data.results.length > 0 && <Summary paperId={paperId} />}
        </>
      )}
    </div>
  )
}

function UploadForm({
  paperId,
  setup,
  onStarted,
}: {
  paperId: number
  setup: Setup
  onStarted: (id: number) => void
}) {
  const queryClient = useQueryClient()
  const [question, setQuestion] = useState<File[]>([])
  const [sheets, setSheets] = useState<File[]>([])
  // Keyed by the file itself, so removing one row cannot shift another's number.
  const [typed, setTyped] = useState(() => new Map<File, string>())
  const rollOf = (file: File) => typed.get(file) ?? rollFromName(file.name)
  const names = new Map(setup.roster.map((r) => [String(r.roll_no), r.name]))
  const ready = question.length === 1 && sheets.length > 0 && sheets.every((f) => names.has(rollOf(f)))

  const submit = useMutation({
    mutationFn: () => {
      const form = new FormData()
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
      onStarted(batch.id)
      void queryClient.invalidateQueries({ queryKey: ['analysis-batches', paperId] })
    },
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
        <Button className="w-fit" disabled={!ready || submit.isPending} onClick={() => submit.mutate()}>
          {submit.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
          Analyse {sheets.length || ''}
        </Button>
      </CardContent>
    </Card>
  )
}

function Batch({ id, paperId }: { id: number; paperId: number }) {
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
              <TableHead className="text-right">Feedback</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {b.items.map((item) => (
              <TableRow key={item.id}>
                <TableCell>{item.roll_no ?? '—'}</TableCell>
                <TableCell>{item.student}</TableCell>
                <TableCell>
                  <ToneBadge tone={TONE[item.status]}>{LABEL[item.status]}</ToneBadge>
                  {item.error && <div className="text-xs text-destructive">{item.error}</div>}
                </TableCell>
                <TableCell className="text-right">
                  {(item.status === 'done' || item.status === 'released') && (
                    <Button size="sm" variant="outline" onClick={() => setReviewing(item.id)}>
                      {item.status === 'done' ? 'Review' : 'View'}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <div className="flex flex-wrap gap-2">
          {toReview > 0 && (
            <Button
              disabled={release.isPending}
              onClick={() => {
                if (window.confirm(`Release ${toReview} result(s) to students without further edits?`))
                  release.mutate()
              }}
            >
              Release all {toReview}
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

function Review({ id, onClose }: { id: number; onClose: () => void }) {
  const detail = useQuery({
    queryKey: ['analysis', id],
    queryFn: ({ signal }) => apiFetch<AnalysisReview>(`/analyses/${id}/`, { signal }),
    gcTime: 0,
  })
  return (
    <Dialog open onClose={onClose} title={detail.data ? detail.data.student : 'Feedback'} side>
      <ErrorAlert error={detail.error} />
      {detail.isPending && <Skeleton className="h-64" />}
      {detail.data?.result_json && <ReviewForm analysis={detail.data} onReleased={onClose} />}
    </Dialog>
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
