import { Info } from 'lucide-react'

import { ToneBadge } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import type { AnalysisResult } from '@/types/college'

const STRENGTH = {
  strong: { width: 'w-full', colour: 'bg-status-good', label: 'Strong' },
  ok: { width: 'w-2/3', colour: 'bg-status-warn', label: 'OK' },
  weak: { width: 'w-1/3', colour: 'bg-status-bad', label: 'Weak' },
}
const VERDICT_TONE = { correct: 'good', partial: 'warn', incorrect: 'bad', unanswered: 'neutral' } as const

export function AnalysisResultView({ result }: { result: AnalysisResult }) {
  const areas = [...result.improvement_areas].sort((a, b) => a.priority - b.priority)

  return (
    <div className="grid gap-4">
      <Alert>
        <Info aria-hidden />
        <AlertDescription className="text-foreground">
          <strong>AI estimate, not your teacher's marks.</strong> Confidence: {result.confidence}.
        </AlertDescription>
      </Alert>

      <Card>
        <CardHeader>
          <CardTitle>What to improve</CardTitle>
          <CardDescription>{result.summary}</CardDescription>
        </CardHeader>
        <CardContent>
          <ol className="grid gap-3">
            {areas.map((area, i) => (
              <li key={`${area.topic}-${i}`} className="flex gap-3">
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-accent text-xs font-semibold">
                  {i + 1}
                </span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 font-medium">
                    {area.topic}
                    {area.repeated && <ToneBadge tone="warn">Seen before</ToneBadge>}
                  </div>
                  <p className="text-muted-foreground">{area.why}</p>
                  <p>Practise: {area.what_to_practice}</p>
                </div>
              </li>
            ))}
          </ol>
          {areas.length === 0 && <p className="text-muted-foreground">No weak areas were found.</p>}
        </CardContent>
      </Card>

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
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Q</TableHead>
                <TableHead>Topic</TableHead>
                <TableHead>Verdict</TableHead>
                <TableHead className="text-right">Estimate</TableHead>
                <TableHead>Issue and fix</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {result.questions.map((q) => (
                <TableRow key={q.no} className="align-top">
                  <TableCell>{q.no}</TableCell>
                  <TableCell className="whitespace-normal">{q.topic}</TableCell>
                  <TableCell>
                    <ToneBadge tone={VERDICT_TONE[q.verdict]}>{q.verdict}</ToneBadge>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {q.est_marks ?? '—'}
                    {q.max_marks !== null && ` / ${q.max_marks}`}
                  </TableCell>
                  <TableCell className="min-w-48 whitespace-normal">
                    <div>{q.issue}</div>
                    {q.fix && <div className="text-muted-foreground">{q.fix}</div>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {result.limitations.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-muted-foreground">
          {result.limitations.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
