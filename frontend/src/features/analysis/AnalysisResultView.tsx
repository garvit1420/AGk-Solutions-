import type { ReactNode } from 'react'
import { CircleCheck, CircleX, Info, Target } from 'lucide-react'

import { ToneBadge } from '@/components/common'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import type { AnalysisResult } from '@/types/college'

const STRENGTH = {
  strong: { width: 'w-full', colour: 'bg-status-good', label: 'Strong' },
  ok: { width: 'w-2/3', colour: 'bg-status-warn', label: 'OK' },
  weak: { width: 'w-1/3', colour: 'bg-status-bad', label: 'Weak' },
}
const VERDICT = {
  correct: { tone: 'good', label: 'Correct', edge: 'border-l-status-good' },
  partial: { tone: 'warn', label: 'Partly correct', edge: 'border-l-status-warn' },
  incorrect: { tone: 'bad', label: 'Incorrect', edge: 'border-l-status-bad' },
  unanswered: { tone: 'neutral', label: 'Not answered', edge: 'border-l-border' },
} as const

export function AnalysisResultView({ result }: { result: AnalysisResult }) {
  const areas = [...result.improvement_areas].sort((a, b) => a.priority - b.priority)
  // Older analyses have no list of their own, so their strong topics stand in.
  const wentWell =
    result.went_well ??
    result.topics
      .filter((t) => t.strength === 'strong')
      .map((t) => ({ topic: t.name, detail: `You did well on question ${t.evidence.join(', ')}.` }))

  // Likewise, the problem found in each answer that lost marks.
  const gaps =
    result.gaps ??
    result.questions
      .filter((q) => q.verdict !== 'correct' && q.issue)
      .map((q) => ({ topic: q.topic, missing: q.issue }))

  // A total is only shown when every question has both numbers.
  const checked = result.questions.every((q) => q.awarded !== undefined)
  const marksOf = (q: AnalysisResult['questions'][number]) => q.awarded ?? q.est_marks
  const scored = result.questions.every((q) => marksOf(q) !== null && q.max_marks !== null)
  const got = result.questions.reduce((sum, q) => sum + (marksOf(q) ?? 0), 0)
  const outOf = result.questions.reduce((sum, q) => sum + (q.max_marks ?? 0), 0)

  return (
    <div className="grid gap-4">
      <Card>
        <CardContent className="flex flex-wrap items-center gap-5">
          {scored && outOf > 0 && (
            <div className="shrink-0 rounded-xl bg-accent px-5 py-3 text-center">
              <div className="text-3xl font-semibold tabular-nums">
                {got}
                <span className="text-base text-muted-foreground"> / {outOf}</span>
              </div>
              <div className="text-xs text-muted-foreground">{checked ? "Teacher's marks" : 'AI estimate'}</div>
            </div>
          )}
          <p className="min-w-56 flex-1 leading-relaxed">{result.summary}</p>
          <p className="flex w-full items-center gap-1.5 text-xs text-muted-foreground">
            <Info className="size-3.5 shrink-0" aria-hidden />
            {checked
              ? 'Your teacher checked these marks. The comments are written by AI.'
              : `This is an AI estimate, not your teacher's marks. Confidence: ${result.confidence}.`}
          </p>
        </CardContent>
      </Card>

      <div className="@container">
        <div className="grid gap-4 @3xl:grid-cols-3">
          <Section
            title="What went well"
            icon={<CircleCheck className="size-5 text-status-good" aria-hidden />}
            edge="border-l-status-good"
            empty={wentWell.length === 0 ? 'Nothing stood out yet. Start with the points below.' : null}
          >
            {wentWell.map((item, i) => (
              <li key={`${item.topic}-${i}`} className="flex gap-3">
                <CircleCheck className="mt-0.5 size-4 shrink-0 text-status-good" aria-hidden />
                <div className="min-w-0">
                  <div className="font-medium">{item.topic}</div>
                  <p className="text-muted-foreground">{item.detail}</p>
                </div>
              </li>
            ))}
          </Section>

          <Section
            title="Areas of gaps"
            icon={<CircleX className="size-5 text-status-bad" aria-hidden />}
            edge="border-l-status-bad"
            empty={gaps.length === 0 ? 'No gaps were found.' : null}
          >
            {gaps.map((gap, i) => (
              <li key={`${gap.topic}-${i}`} className="flex gap-3">
                <CircleX className="mt-0.5 size-4 shrink-0 text-status-bad" aria-hidden />
                <div className="min-w-0">
                  <div className="font-medium">{gap.topic}</div>
                  <p className="text-muted-foreground">{gap.missing}</p>
                </div>
              </li>
            ))}
          </Section>

          <Section
            title="Areas of improvement"
            icon={<Target className="size-5 text-status-warn" aria-hidden />}
            edge="border-l-status-warn"
            empty={areas.length === 0 ? 'No weak areas were found.' : null}
          >
            {areas.map((area, i) => (
              <li key={`${area.topic}-${i}`} className="flex gap-3">
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-accent text-xs font-semibold">
                  {i + 1}
                </span>
                <div className="grid min-w-0 gap-1.5">
                  <div className="flex flex-wrap items-center gap-2 font-medium">
                    {area.topic}
                    {area.repeated && <ToneBadge tone="warn">Seen before</ToneBadge>}
                  </div>
                  <p className="text-muted-foreground">{area.why}</p>
                  <p className="rounded-lg bg-muted px-3 py-2">
                    <span className="font-medium">Practise: </span>
                    {area.what_to_practice}
                  </p>
                </div>
              </li>
            ))}
          </Section>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Topic strength</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="grid gap-2.5">
            {result.topics.map((topic) => {
              const s = STRENGTH[topic.strength]
              return (
                <li key={topic.name} className="grid gap-1">
                  <div className="flex justify-between gap-2">
                    <span className="truncate">{topic.name}</span>
                    <span className="text-muted-foreground">{s.label}</span>
                  </div>
                  <div className="h-2 rounded-full bg-muted">
                    <div className={cn('h-2 rounded-full', s.width, s.colour)} />
                  </div>
                </li>
              )
            })}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Question by question</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="grid gap-3">
            {result.questions.map((q) => {
              const v = VERDICT[q.verdict]
              return (
                <li key={q.no} className={cn('grid gap-1.5 rounded-lg border border-l-4 p-3', v.edge)}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">
                      Q{q.no}. {q.topic}
                    </span>
                    <ToneBadge tone={v.tone}>{v.label}</ToneBadge>
                    <span className="ml-auto tabular-nums">
                      {marksOf(q) ?? '—'}
                      {q.max_marks !== null && ` / ${q.max_marks}`}
                    </span>
                  </div>
                  {q.issue && <p className="text-muted-foreground">{q.issue}</p>}
                  {q.fix && (
                    <p>
                      <span className="font-medium">How to fix: </span>
                      {q.fix}
                    </p>
                  )}
                </li>
              )
            })}
          </ul>
        </CardContent>
      </Card>

      {result.limitations.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-muted-foreground">
          {result.limitations
            .filter((text) => !checked || !text.startsWith('Marks are estimates'))
            .map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Section({
  title,
  icon,
  edge,
  empty,
  children,
}: {
  title: string
  icon: ReactNode
  edge: string
  empty: string | null
  children: ReactNode
}) {
  return (
    <Card className={cn('border-l-4', edge)}>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {icon}
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {empty ? <p className="text-muted-foreground">{empty}</p> : <ul className="grid gap-4">{children}</ul>}
      </CardContent>
    </Card>
  )
}
