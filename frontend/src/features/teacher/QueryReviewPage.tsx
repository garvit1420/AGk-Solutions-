import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Loader2 } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { ErrorAlert, PageHeader, Select, Textarea } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Proofs, QueryStatusBadge, Timeline } from '@/features/queries/parts'
import { apiFetch } from '@/lib/api'
import type { QueryStatus, ReviewQuery } from '@/types/portal'

const ACTION: Partial<Record<QueryStatus, string>> = {
  under_review: 'Start review',
  resolved: 'Resolve without changing marks',
  rejected: 'Reject',
}

const markText = (paper: ReviewQuery['papers'][number]) =>
  paper.absent ? 'Absent' : (paper.marks ?? 'Not entered')

export function QueryReviewPage() {
  const { queryId } = useParams()
  const queryClient = useQueryClient()
  const key = ['queries', 'detail', queryId]
  const detail = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiFetch<ReviewQuery>(`/queries/${queryId}/`, { signal }),
  })
  const [remark, setRemark] = useState('')
  const [correcting, setCorrecting] = useState(false)

  const done = (data: ReviewQuery) => {
    queryClient.setQueryData(key, data)
    void queryClient.invalidateQueries({ queryKey: ['queries'] })
    setRemark('')
    setCorrecting(false)
  }
  const move = useMutation({
    mutationFn: (to_status: QueryStatus) =>
      apiFetch<ReviewQuery>(`/queries/${queryId}/status/`, { method: 'POST', body: { to_status, remark } }),
    onSuccess: done,
  })
  const q = detail.data

  return (
    <div className="grid gap-4">
      <Link to="/teacher/queries" className="flex items-center gap-1 text-sm text-muted-foreground hover:underline">
        <ArrowLeft className="size-4" aria-hidden /> All queries
      </Link>
      <ErrorAlert error={detail.error} fallback="Could not load this query." />
      {detail.isPending && <Skeleton className="h-96 rounded-xl" />}
      {q && (
        <>
          <PageHeader
            title={`#${q.id} ${q.kind_label}`}
            description={`${q.student.name} · Roll ${q.student.roll_no ?? '—'} · ${q.student.admission_number}`}
            actions={<QueryStatusBadge status={q.status} />}
          />
          <Card>
            <CardHeader>
              <CardTitle>
                {q.category_label}
                {q.subject && ` · ${q.subject}`}
              </CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4">
              <p className="text-sm whitespace-pre-line">{q.description}</p>
              {q.triage && (
                <p className="rounded-lg bg-muted p-2 text-sm">
                  <span className="font-medium">AI hint:</span> {q.triage.summary}
                  {q.triage.likely_duplicate && ' Looks like a repeat of an earlier query.'}
                  <span className="block text-xs text-muted-foreground">A suggestion only. Check it yourself.</span>
                </p>
              )}
              <Proofs proofs={q.proofs} base={`/queries/${q.id}`} />
              {q.papers.length > 0 && (
                <div className="grid gap-1 text-sm">
                  <div className="font-medium">Current marks</div>
                  {q.papers.map((p) => (
                    <div key={p.id} className="flex justify-between gap-3 border-b py-1 last:border-b-0">
                      <span>{p.name}</span>
                      <span className="tabular-nums">
                        {markText(p)} / {p.max_marks}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {(q.next_statuses.length > 0 || q.can_correct_marks) && (
            <Card>
              <CardContent className="grid gap-3">
                <ErrorAlert error={move.error} />
                <div className="grid gap-1.5">
                  <Label htmlFor="remark">
                    {q.status === 'submitted' ? 'Remark (needed to reject)' : 'Remark (the student sees this)'}
                  </Label>
                  <Textarea id="remark" maxLength={500} value={remark} onChange={(e) => setRemark(e.target.value)} />
                </div>
                <div className="flex flex-wrap gap-2">
                  {q.can_correct_marks && q.papers.length > 0 && (
                    <Button onClick={() => setCorrecting(true)}>Resolve with new marks</Button>
                  )}
                  {q.next_statuses.map((status) => (
                    <Button
                      key={status}
                      variant={status === 'under_review' ? 'default' : 'outline'}
                      disabled={move.isPending || (status !== 'under_review' && !remark.trim())}
                      onClick={() => move.mutate(status)}
                    >
                      {status === 'resolved' && q.kind === 'copy_view' ? 'Approve viewing' : ACTION[status]}
                    </Button>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>History</CardTitle>
            </CardHeader>
            <CardContent>
              <Timeline events={q.events} />
            </CardContent>
          </Card>

          {correcting && <CorrectMarks query={q} onClose={() => setCorrecting(false)} onDone={done} />}
        </>
      )}
    </div>
  )
}

function CorrectMarks({
  query,
  onClose,
  onDone,
}: {
  query: ReviewQuery
  onClose: () => void
  onDone: (data: ReviewQuery) => void
}) {
  const [paperId, setPaperId] = useState(query.papers[0]?.id ?? 0)
  const [marks, setMarks] = useState('')
  const [remark, setRemark] = useState('')
  const [confirming, setConfirming] = useState(false)
  const paper = query.papers.find((p) => p.id === paperId)
  const value = Number(marks)
  const valid = marks !== '' && value >= 0 && value <= (paper?.max_marks ?? 0)

  const save = useMutation({
    mutationFn: () =>
      apiFetch<ReviewQuery>(`/queries/${query.id}/resolve-with-marks/`, {
        method: 'POST',
        body: { paper_id: paperId, new_marks: marks, remark: remark.trim() },
      }),
    onSuccess: onDone,
  })

  return (
    <Dialog open onClose={onClose} title="Resolve with new marks" description={query.subject ?? undefined}>
      <ErrorAlert error={save.error} fallback="Could not save the new marks." />
      {confirming && paper ? (
        <>
          <p className="text-sm">
            {paper.name} for {query.student.name} will change from <strong>{markText(paper)}</strong> to{' '}
            <strong>{value}</strong> out of {paper.max_marks}, and the result will be recomputed.
          </p>
          <div className="flex gap-2">
            <Button disabled={save.isPending} onClick={() => save.mutate()}>
              {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
              Change marks and resolve
            </Button>
            <Button variant="outline" onClick={() => setConfirming(false)}>
              Back
            </Button>
          </div>
        </>
      ) : (
        <>
          <div className="grid gap-1.5">
            <Label htmlFor="paper">Paper</Label>
            <Select id="paper" value={paperId} onChange={(e) => setPaperId(Number(e.target.value))}>
              {query.papers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} (now {markText(p)})
                </option>
              ))}
            </Select>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="new-marks">New marks (out of {paper?.max_marks})</Label>
            <Input
              id="new-marks"
              type="number"
              min="0"
              step="0.01"
              max={paper?.max_marks}
              value={marks}
              onChange={(e) => setMarks(e.target.value)}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="mark-remark">Reason (the student sees this)</Label>
            <Textarea id="mark-remark" maxLength={500} value={remark} onChange={(e) => setRemark(e.target.value)} />
          </div>
          <Button disabled={!valid || !remark.trim()} onClick={() => setConfirming(true)}>
            Review the change
          </Button>
        </>
      )}
    </Dialog>
  )
}
