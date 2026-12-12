import { type FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, CircleDashed, Loader2, Trash2, X } from 'lucide-react'
import { useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader, Select, ToneBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Dropzone } from '@/components/ui/dropzone'
import { Label } from '@/components/ui/label'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type {
  AnalysisDetail,
  AnalysisStatus,
  AnalysisSummary,
  MySubject,
  MySubjectDetail,
  Weakness,
} from '@/types/college'
import { AnalysisResultView } from './AnalysisResultView'

const STAGES: [string, string][] = [
  ['render', 'Preparing pages'],
  ['extract_questions', 'Reading the question paper'],
  ['extract_answers', 'Reading your answers'],
  ['evaluate', 'Checking each answer'],
  ['aggregate', 'Finding what to improve'],
]
const STATUS_TONE: Record<AnalysisStatus, 'good' | 'bad' | 'info' | 'neutral'> = {
  queued: 'info',
  running: 'info',
  done: 'good',
  failed: 'bad',
  cancelled: 'neutral',
}
const isActive = (status?: AnalysisStatus) => status === 'queued' || status === 'running'

function StepList({ analysis }: { analysis: AnalysisDetail }) {
  return (
    <ol className="grid gap-2" aria-live="polite">
      {STAGES.map(([name, label]) => {
        const state = analysis.steps.find((s) => s.name === name)?.status
        return (
          <li key={name} className="flex items-center gap-2.5">
            {state === 'done' ? (
              <Check className="size-4 text-status-good" aria-label="done" />
            ) : state === 'failed' ? (
              <X className="size-4 text-destructive" aria-label="failed" />
            ) : state === 'running' && isActive(analysis.status) ? (
              <Loader2 className="size-4 animate-spin text-primary" aria-label="running" />
            ) : (
              <CircleDashed className="size-4 text-muted-foreground" aria-label="not started" />
            )}
            <span className={state ? '' : 'text-muted-foreground'}>{label}</span>
          </li>
        )
      })}
    </ol>
  )
}

function UploadForm({ onStarted }: { onStarted: (id: number) => void }) {
  const queryClient = useQueryClient()
  const [subject, setSubject] = useState('')
  const [paper, setPaper] = useState('')
  const [question, setQuestion] = useState<File[]>([])
  const [answers, setAnswers] = useState<File[]>([])

  const subjects = useQuery({
    queryKey: ['my-subjects'],
    queryFn: ({ signal }) => apiFetch<{ results: MySubject[] }>('/me/subjects/', { signal }),
  })
  // Linking a paper is optional; the list needs a visible result, so it may be empty.
  const papers = useQuery({
    queryKey: ['my-subject', subject, null],
    queryFn: ({ signal }) => apiFetch<MySubjectDetail>(`/me/subjects/${subject}/`, { signal }),
    enabled: !!subject,
  })

  const submit = useMutation({
    mutationFn: () => {
      const form = new FormData()
      form.set('subject_id', subject)
      if (paper) form.set('paper_id', paper)
      for (const file of question) form.set('question_paper', file)
      for (const file of answers) form.append('answer_sheet', file)
      return apiFetch<{ id: number }>('/me/analyses/', { method: 'POST', body: form })
    },
    onSuccess: ({ id }) => {
      setQuestion([])
      setAnswers([])
      void queryClient.invalidateQueries({ queryKey: ['analyses'] })
      onStarted(id)
    },
  })

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    submit.mutate()
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>New analysis</CardTitle>
        <CardDescription>
          PDF, PNG or JPEG. An AI model reads your files, which are deleted afterwards unless your college keeps them.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="grid gap-4">
          <ErrorAlert error={submit.error} fallback="Could not upload the files." />
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="grid gap-1.5">
              <Label htmlFor="subject">Subject</Label>
              <Select
                id="subject"
                value={subject}
                onChange={(e) => {
                  setSubject(e.target.value)
                  setPaper('')
                }}
                required
              >
                <option value="">Choose a subject</option>
                {subjects.data?.results.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </Select>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="paper">Paper (optional)</Label>
              <Select id="paper" value={paper} onChange={(e) => setPaper(e.target.value)} disabled={!papers.data}>
                <option value="">Not linked to a paper</option>
                {papers.data?.papers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.exam_name}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Dropzone label="Question paper" hint="One file" files={question} onChange={setQuestion} />
            <Dropzone label="Answer sheet" hint="Up to 5 files" files={answers} onChange={setAnswers} maxFiles={5} />
          </div>
          <Button
            type="submit"
            className="w-fit"
            disabled={submit.isPending || !subject || !question.length || !answers.length}
          >
            {submit.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Analyse
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}

function CurrentAnalysis({ id, onDeleted }: { id: number; onDeleted: () => void }) {
  const queryClient = useQueryClient()
  const detail = useQuery({
    queryKey: ['analysis', id],
    queryFn: async ({ signal }) => {
      const data = await apiFetch<AnalysisDetail>(`/me/analyses/${id}/`, { signal })
      if (!isActive(data.status)) {
        void queryClient.invalidateQueries({ queryKey: ['analyses'] })
        void queryClient.invalidateQueries({ queryKey: ['weaknesses'] })
      }
      return data
    },
    refetchInterval: (query) => (isActive(query.state.data?.status) ? 3000 : false),
  })
  const cancel = useMutation({
    mutationFn: () => apiFetch(`/me/analyses/${id}/cancel/`, { method: 'POST' }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['analysis', id] }),
  })
  const remove = useMutation({
    mutationFn: () => apiFetch(`/me/analyses/${id}/`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['analyses'] })
      onDeleted()
    },
  })
  const a = detail.data

  if (!a) return <ErrorAlert error={detail.error} fallback="Could not load this analysis." />

  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            {a.subject_name} <ToneBadge tone={STATUS_TONE[a.status]}>{a.status}</ToneBadge>
          </CardTitle>
          <CardDescription>{formatDateTime(a.created_at)}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {a.status !== 'done' && <StepList analysis={a} />}
          {a.error && <p className="text-destructive">{a.error}</p>}
          <ErrorAlert error={cancel.error ?? remove.error} />
          <div className="flex gap-2">
            {isActive(a.status) && (
              <Button variant="outline" onClick={() => cancel.mutate()} disabled={cancel.isPending}>
                Cancel
              </Button>
            )}
            <Button
              variant="destructive"
              onClick={() => {
                if (window.confirm('Delete this analysis?')) remove.mutate()
              }}
              disabled={remove.isPending}
            >
              <Trash2 aria-hidden /> Delete
            </Button>
          </div>
        </CardContent>
      </Card>
      {a.result_json && <AnalysisResultView result={a.result_json} />}
    </div>
  )
}

export function StudyAnalysisPage() {
  const [params, setParams] = useSearchParams()
  const selected = Number(params.get('id')) || null
  const select = (id: number | null) => setParams(id ? { id: String(id) } : {})

  const history = useQuery({
    queryKey: ['analyses'],
    queryFn: ({ signal }) => apiFetch<{ results: AnalysisSummary[] }>('/me/analyses/', { signal }),
  })
  const weaknesses = useQuery({
    queryKey: ['weaknesses'],
    queryFn: ({ signal }) => apiFetch<{ results: Weakness[] }>('/me/weaknesses/', { signal }),
  })
  const recurring = weaknesses.data?.results.filter((w) => w.times_seen > 1) ?? []

  return (
    <div className="grid gap-6">
      <PageHeader
        title="Study analysis"
        description="Upload a question paper and your answer sheet to see what to work on. AI estimate, not your teacher's marks."
      />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="grid content-start gap-4 lg:col-span-2">
          <UploadForm onStarted={select} />
          {selected && <CurrentAnalysis key={selected} id={selected} onDeleted={() => select(null)} />}
        </div>
        <div className="grid content-start gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Recurring weak topics</CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="grid gap-2">
                {recurring.map((w) => (
                  <li key={`${w.subject}-${w.topic}`} className="flex justify-between gap-2">
                    <span className="min-w-0">
                      {w.topic}
                      <span className="block text-xs text-muted-foreground">{w.subject_name}</span>
                    </span>
                    <span className="text-muted-foreground tabular-nums">{w.times_seen}×</span>
                  </li>
                ))}
              </ul>
              {recurring.length === 0 && (
                <p className="text-muted-foreground">Topics that come up as weak more than once appear here.</p>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>History</CardTitle>
            </CardHeader>
            <CardContent>
              <ErrorAlert error={history.error} fallback="Could not load your history." />
              <ul className="grid gap-1">
                {history.data?.results.map((a) => (
                  <li key={a.id}>
                    <button
                      type="button"
                      onClick={() => select(a.id)}
                      aria-current={a.id === selected}
                      className="flex w-full items-center justify-between gap-2 rounded-lg p-2 text-left hover:bg-muted aria-[current=true]:bg-accent"
                    >
                      <span className="min-w-0">
                        <span className="block truncate">{a.subject_name}</span>
                        <span className="block text-xs text-muted-foreground">{formatDateTime(a.created_at)}</span>
                      </span>
                      <ToneBadge tone={STATUS_TONE[a.status]}>{a.status}</ToneBadge>
                    </button>
                  </li>
                ))}
              </ul>
              {history.data?.results.length === 0 && <p className="text-muted-foreground">No analyses yet.</p>}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
