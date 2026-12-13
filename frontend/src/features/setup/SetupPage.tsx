import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Loader2, Plus, X } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorAlert, PageHeader, Select, SuccessAlert, Textarea, ToneBadge } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { useCurrentUser } from '@/features/auth/currentUser'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api'
import type { PapersResult, SetupClass, SetupStatus } from '@/types/api'

const DEFAULT_SUBJECTS = 'English\nHindi\nMathematics\nScience\nSocial Science'

/** The principal's checklist: everything a school needs before teachers can enter marks. */
export function SetupPage() {
  const period = useCurrentUser().term_label.toLowerCase()
  const queryClient = useQueryClient()
  const status = useQuery({
    queryKey: ['setup'],
    queryFn: ({ signal }) => apiFetch<SetupStatus>('/setup/', { signal }),
  })

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ['setup'] })
    // The term picker, paper lists and class picker all read what setup creates.
    void queryClient.invalidateQueries({ queryKey: ['terms'] })
    void queryClient.invalidateQueries({ queryKey: ['exams'] })
    void queryClient.invalidateQueries({ queryKey: ['teaching'] })
  }

  const data = status.data
  const hasYear = !!data?.year
  const classes = data?.classes ?? []
  const subjectsDone = classes.length > 0 && classes.every((c) => c.subjects > 0)
  const schemeDone = classes.length > 0 && classes.every((c) => c.scheme)
  const papersDone = !!data && data.schemes.length > 0 && data.papers_missing === 0

  return (
    <div className="grid gap-4">
      <PageHeader
        title="College setup"
        description="Do these four steps once, in order. After that teachers can choose their sections and enter marks. Every step is safe to repeat: nothing that already exists is changed or duplicated."
        actions={
          <Link to="/" className={buttonVariants({ variant: 'outline', size: 'sm' })}>
            Back to dashboard
          </Link>
        }
      />
      <ErrorAlert error={status.error} fallback="Could not load the setup." />
      {status.isPending && <Skeleton className="h-40" />}

      {data && (
        <>
          <Step n={1} title="Academic year" done={hasYear}>
            <YearStep status={data} onDone={refresh} />
          </Step>
          <Step n={2} title={`Subjects for each ${period}`} done={subjectsDone}>
            <SubjectsStep classes={classes} onDone={refresh} />
          </Step>
          <Step n={3} title="Exam structure" done={schemeDone}>
            <SchemeStep status={data} onDone={refresh} />
          </Step>
          <Step n={4} title="Create the exam papers" done={papersDone}>
            <PapersStep status={data} ready={hasYear && data.schemes.length > 0} onDone={refresh} />
          </Step>
        </>
      )}
    </div>
  )
}

function Step({ n, title, done, children }: { n: number; title: string; done: boolean; children: React.ReactNode }) {
  return (
    <Card className="py-4">
      <CardHeader className="pb-0">
        <CardTitle className="flex items-center gap-3 text-base">
          <span
            className={`flex size-6 items-center justify-center rounded-full text-xs font-semibold ${
              done ? 'bg-emerald-600 text-white' : 'bg-muted text-muted-foreground'
            }`}
            aria-hidden
          >
            {done ? <Check className="size-3.5" /> : n}
          </span>
          {title}
          {done && <ToneBadge tone="good">Done</ToneBadge>}
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">{children}</CardContent>
    </Card>
  )
}

function Hint({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>
}

// --- step 1 -------------------------------------------------------------------

function YearStep({ status, onDone }: { status: SetupStatus; onDone: () => void }) {
  // Starts on 1 April of the current calendar year, the usual Indian session.
  const [start, setStart] = useState(() => `${new Date().getFullYear()}-04-01`)
  const [end, setEnd] = useState(() => `${new Date().getFullYear() + 1}-03-31`)
  const create = useMutation({
    mutationFn: () => apiFetch('/setup/year/', { method: 'POST', body: { start_date: start, end_date: end } }),
    onSuccess: onDone,
  })

  if (status.year) return <Hint>Current session: <strong className="text-foreground">{status.year.name}</strong>.</Hint>
  return (
    <>
      <Hint>The session the students and exams belong to, for example 1 April to 31 March.</Hint>
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm">
          Starts on
          <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} className="w-44" />
        </label>
        <label className="grid gap-1 text-sm">
          Ends on
          <Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className="w-44" />
        </label>
        <Button disabled={create.isPending || !start || !end} onClick={() => create.mutate()}>
          {create.isPending && <Loader2 className="animate-spin" aria-hidden />} Start this session
        </Button>
      </div>
      <ErrorAlert error={create.error} fallback="Could not create the academic year." />
    </>
  )
}

// --- step 2 -------------------------------------------------------------------

function SubjectsStep({ classes, onDone }: { classes: SetupClass[]; onDone: () => void }) {
  const period = useCurrentUser().term_label.toLowerCase()
  const [text, setText] = useState(DEFAULT_SUBJECTS)
  // Until the principal chooses, every class that has no subjects yet is ticked.
  const [picked, setPicked] = useState<Set<number> | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const chosen = picked ?? new Set(classes.filter((c) => c.subjects === 0).map((c) => c.id))

  const add = useMutation({
    mutationFn: () =>
      apiFetch<{ created: number; skipped: number }>('/setup/subjects/', {
        method: 'POST',
        body: { class_levels: [...chosen], subjects: text.split('\n') },
      }),
    onMutate: () => setNotice(null),
    onSuccess: (r) => {
      setNotice(
        r.created
          ? `Added ${r.created} subjects${r.skipped ? ` (${r.skipped} were already there)` : ''}.`
          : 'Nothing new to add. Those subjects already exist.',
      )
      setPicked(null)
      onDone()
    },
  })

  if (classes.length === 0) {
    return (
      <Hint>
        There are no {period}s yet. Upload your students first, on the{' '}
        <Link to="/students" className="font-medium text-foreground underline">
          Students page
        </Link>
        , and the {period}s and sections are created from that sheet.
      </Hint>
    )
  }

  function toggle(id: number) {
    const next = new Set(chosen)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPicked(next)
  }

  return (
    <>
      <Hint>Type one subject per line. They are added to every {period} you tick. Subjects already there are skipped.</Hint>
      <div className="grid gap-4 md:grid-cols-2">
        <label className="grid gap-1 text-sm">
          Subjects (one per line)
          <Textarea rows={7} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <fieldset className="grid content-start gap-1.5 text-sm">
          <legend className="mb-1">Add to these {period}s</legend>
          {classes.map((c) => (
            <label key={c.id} className="flex items-center gap-2">
              <input type="checkbox" checked={chosen.has(c.id)} onChange={() => toggle(c.id)} />
              <span>{c.name}</span>
              <span className="text-muted-foreground">
                · {c.sections} sections · {c.subjects} subjects
              </span>
            </label>
          ))}
        </fieldset>
      </div>
      <div>
        <Button disabled={add.isPending || chosen.size === 0} onClick={() => add.mutate()}>
          {add.isPending && <Loader2 className="animate-spin" aria-hidden />} Add subjects to {chosen.size}{' '}
          {chosen.size === 1 ? period : `${period}s`}
        </Button>
      </div>
      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={add.error} fallback="Could not add the subjects." />
    </>
  )
}

// --- step 3 -------------------------------------------------------------------

interface DraftExam {
  name: string
  max: string
  /** Which column the marks appear in; left out, it is read from the name. */
  part?: string
}
interface DraftTerm {
  name: string
  weight: string
  exams: DraftExam[]
}

const DEFAULT_TERMS: DraftTerm[] = [
  {
    name: 'Odd Semester',
    weight: '50',
    exams: [
      { name: 'Midterm', max: '30' },
      { name: 'End Term', max: '70' },
    ],
  },
  {
    name: 'Even Semester',
    weight: '50',
    exams: [
      { name: 'Midterm', max: '30' },
      { name: 'End Term', max: '70' },
    ],
  },
]

function SchemeStep({ status, onDone }: { status: SetupStatus; onDone: () => void }) {
  const period = useCurrentUser().term_label.toLowerCase()
  const open = status.classes.filter((c) => !c.scheme)
  const [terms, setTerms] = useState<DraftTerm[]>(DEFAULT_TERMS)
  const [picked, setPicked] = useState<Set<number> | null>(null)
  const [name, setName] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  const chosen = picked ?? new Set(open.map((c) => c.id))
  const total = terms.reduce((sum, t) => sum + (Number(t.weight) || 0), 0)

  const create = useMutation({
    mutationFn: () =>
      apiFetch('/setup/scheme/', {
        method: 'POST',
        body: {
          name,
          class_levels: [...chosen],
          terms: terms.map((t) => ({
            name: t.name,
            weight_percent: t.weight,
            components: t.exams.map((e) => ({ name: e.name, max_marks: e.max, part: e.part ?? '' })),
          })),
        },
      }),
    onMutate: () => setNotice(null),
    onSuccess: () => {
      setNotice('Exam structure saved.')
      setPicked(null)
      setName('')
      onDone()
    },
  })

  function updateTerm(index: number, patch: Partial<DraftTerm>) {
    setTerms(terms.map((t, i) => (i === index ? { ...t, ...patch } : t)))
  }
  function updateExam(ti: number, ei: number, patch: Partial<DraftExam>) {
    setTerms(
      terms.map((t, i) =>
        i === ti ? { ...t, exams: t.exams.map((e, j) => (j === ei ? { ...e, ...patch } : e)) } : t,
      ),
    )
  }
  function toggle(id: number) {
    const next = new Set(chosen)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPicked(next)
  }

  return (
    <>
      {status.schemes.map((scheme) => (
        <div key={scheme.id} className="rounded-lg border bg-muted/30 p-3 text-sm">
          <div className="font-medium">
            {scheme.name} <span className="font-normal text-muted-foreground">· {scheme.classes.join(', ')}</span>
          </div>
          <ul className="mt-1 grid gap-0.5 text-muted-foreground">
            {scheme.terms.map((t) => (
              <li key={t.id}>
                <span className="text-foreground">{t.name}</span> ({Number(t.weight_percent)}% of the result):{' '}
                {t.components.map((c) => `${c.name} out of ${Number(c.max_marks)}`).join(', ')}
              </li>
            ))}
          </ul>
        </div>
      ))}

      {!status.year && <Hint>Finish step 1 first.</Hint>}
      {status.year && open.length === 0 && status.classes.length > 0 && (
        <Hint>Every {period} has an exam structure. To change one later, ask your administrator.</Hint>
      )}
      {status.year && status.classes.length === 0 && <Hint>Upload your students first, so the {period}s and sections exist.</Hint>}

      {status.year && open.length > 0 && (
        <>
          <Hint>
            Terms and the exams inside each one. The percentages say how much each term counts towards the final
            result, and must add up to 100. You cannot edit this later from here, so check it before saving.
          </Hint>
          <div className="grid gap-3">
            {terms.map((t, ti) => (
              <div key={ti} className="grid gap-2 rounded-lg border p-3">
                <div className="flex flex-wrap items-end gap-3">
                  <label className="grid gap-1 text-sm">
                    Term name
                    <Input value={t.name} onChange={(e) => updateTerm(ti, { name: e.target.value })} className="w-44" />
                  </label>
                  <label className="grid gap-1 text-sm">
                    Counts for (%)
                    <Input
                      inputMode="decimal"
                      value={t.weight}
                      onChange={(e) => updateTerm(ti, { weight: e.target.value })}
                      className="w-24"
                    />
                  </label>
                  {terms.length > 1 && (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="ml-auto"
                      onClick={() => setTerms(terms.filter((_, i) => i !== ti))}
                    >
                      <X aria-hidden /> Remove term
                    </Button>
                  )}
                </div>
                {t.exams.map((e, ei) => (
                  <div key={ei} className="flex flex-wrap items-end gap-3 pl-3">
                    <label className="grid gap-1 text-sm">
                      Exam
                      <Input value={e.name} onChange={(ev) => updateExam(ti, ei, { name: ev.target.value })} className="w-52" />
                    </label>
                    <label className="grid gap-1 text-sm">
                      Out of
                      <Input
                        inputMode="decimal"
                        value={e.max}
                        onChange={(ev) => updateExam(ti, ei, { max: ev.target.value })}
                        className="w-24"
                      />
                    </label>
                    <label className="grid gap-1 text-sm">
                      Counts as
                      <Select value={e.part ?? ''} onChange={(ev) => updateExam(ti, ei, { part: ev.target.value })}>
                        <option value="">Decide from the name</option>
                        <option value="internal">Internal</option>
                        <option value="external">External</option>
                        <option value="practical">Practical</option>
                      </Select>
                    </label>
                    {t.exams.length > 1 && (
                      <Button
                        variant="ghost"
                        size="sm"
                        aria-label={`Remove ${e.name || 'exam'}`}
                        onClick={() => updateTerm(ti, { exams: t.exams.filter((_, i) => i !== ei) })}
                      >
                        <X aria-hidden />
                      </Button>
                    )}
                  </div>
                ))}
                {t.exams.length < 6 && (
                  <div className="pl-3">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => updateTerm(ti, { exams: [...t.exams, { name: '', max: '' }] })}
                    >
                      <Plus aria-hidden /> Add an exam to {t.name || 'this term'}
                    </Button>
                  </div>
                )}
              </div>
            ))}
            <div className="flex flex-wrap items-center gap-3">
              {terms.length < 4 && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setTerms([...terms, { name: `Term ${terms.length + 1}`, weight: '0', exams: [{ name: '', max: '' }] }])}
                >
                  <Plus aria-hidden /> Add a term
                </Button>
              )}
              <span className={`text-sm ${total === 100 ? 'text-emerald-700' : 'text-amber-700'}`}>
                Terms add up to {total}% {total === 100 ? '✓' : '(must be 100)'}
              </span>
            </div>
          </div>

          <fieldset className="grid gap-1.5 text-sm">
            <legend className="mb-1">Use this for</legend>
            {open.map((c) => (
              <label key={c.id} className="flex items-center gap-2">
                <input type="checkbox" checked={chosen.has(c.id)} onChange={() => toggle(c.id)} />
                {c.name}
              </label>
            ))}
          </fieldset>
          <label className="grid max-w-sm gap-1 text-sm">
            Name (optional)
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. B.Tech 2026-27" />
          </label>
          <div>
            <Button disabled={create.isPending || chosen.size === 0 || total !== 100} onClick={() => create.mutate()}>
              {create.isPending && <Loader2 className="animate-spin" aria-hidden />} Save exam structure
            </Button>
          </div>
        </>
      )}
      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={create.error} fallback="Could not save the exam structure." />
    </>
  )
}

// --- step 4 -------------------------------------------------------------------

function PapersStep({ status, ready, onDone }: { status: SetupStatus; ready: boolean; onDone: () => void }) {
  const [result, setResult] = useState<PapersResult | null>(null)
  const make = useMutation({
    mutationFn: () => apiFetch<PapersResult>('/setup/papers/', { method: 'POST', body: {} }),
    onSuccess: (r) => {
      setResult(r)
      onDone()
    },
  })

  if (!ready) return <Hint>Finish steps 1 to 3 first.</Hint>
  return (
    <>
      <Hint>
        A paper is one exam of one subject for one section, for example Data Structures Midterm for section CSE-A. This makes
        every paper that is missing. Run it again whenever you add a section or a subject.
      </Hint>
      <ul className="grid gap-1 text-sm">
        {status.schemes.flatMap((s) =>
          s.terms.map((t) => (
            <li key={t.id} className="flex items-center gap-2">
              <span className="font-medium">{t.name}</span>
              <span className="text-muted-foreground">
                {t.papers_total - t.papers_missing} of {t.papers_total} papers made
              </span>
              {t.papers_total > 0 && t.papers_missing === 0 && <ToneBadge tone="good">Complete</ToneBadge>}
            </li>
          )),
        )}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={make.isPending || status.papers_missing === 0} onClick={() => make.mutate()}>
          {make.isPending && <Loader2 className="animate-spin" aria-hidden />}
          {status.papers_missing === 0 ? 'No papers missing' : `Create ${status.papers_missing} missing papers`}
        </Button>
        {status.papers_missing === 0 && (
          <Link to="/exams" className={buttonVariants({ variant: 'outline' })}>
            Go to Exams &amp; marks
          </Link>
        )}
      </div>
      {result && result.created > 0 && (
        <SuccessAlert>
          Created {result.created} papers. Teachers can now choose their sections under &ldquo;My sections&rdquo; and
          enter marks.
        </SuccessAlert>
      )}
      {result?.warnings.map((w) => (
        <Alert key={w}>
          <AlertDescription>{w}</AlertDescription>
        </Alert>
      ))}
      <ErrorAlert error={make.error} fallback="Could not create the papers." />
    </>
  )
}
