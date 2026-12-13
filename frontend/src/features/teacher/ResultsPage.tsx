import { type FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil } from 'lucide-react'

import { ErrorAlert, PageHeader, Select, Textarea, ToneBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { apiFetch } from '@/lib/api'
import type { TeacherResult, TeacherResults } from '@/types/college'

function FeedbackDialog({ row, onClose }: { row: TeacherResult; onClose: () => void }) {
  const queryClient = useQueryClient()
  const [text, setText] = useState(row.feedback)
  const save = useMutation({
    mutationFn: () => apiFetch(`/results/${row.id}/feedback/`, { method: 'PATCH', body: { feedback: text } }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['teacher-results'] })
      onClose()
    },
  })

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    save.mutate()
  }

  return (
    <Dialog open onClose={onClose} title={`Feedback for ${row.name}`} description="The student sees this text.">
      <form onSubmit={handleSubmit} className="grid gap-3">
        <Textarea
          aria-label="Feedback"
          className="min-h-40"
          maxLength={1500}
          required
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <ErrorAlert error={save.error} fallback="Could not save the feedback." />
        <Button type="submit" disabled={save.isPending || !text.trim()}>
          {save.isPending ? 'Saving…' : 'Save feedback'}
        </Button>
      </form>
    </Dialog>
  )
}

export function TeacherResultsPage() {
  const [term, setTerm] = useState<number | null>(null)
  const [editing, setEditing] = useState<TeacherResult | null>(null)
  const results = useQuery({
    queryKey: ['teacher-results', term],
    queryFn: ({ signal }) => apiFetch<TeacherResults>('/teacher/results/', { signal, query: { term } }),
  })
  const data = results.data

  return (
    <div className="grid gap-6">
      <PageHeader
        title="Results & feedback"
        description="Computed results for the sections you teach."
        actions={
          (data?.terms.length ?? 0) > 1 && (
            <Select aria-label="Term" value={data?.term ?? ''} onChange={(e) => setTerm(Number(e.target.value))}>
              {data?.terms.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          )
        }
      />
      <ErrorAlert error={results.error} fallback="Could not load results." />
      {results.isPending && <Skeleton className="h-64 rounded-xl" />}
      {data && (
        <Card>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Student</TableHead>
                  <TableHead>Section</TableHead>
                  <TableHead className="text-right">Total</TableHead>
                  <TableHead className="text-right">%</TableHead>
                  <TableHead>Grade</TableHead>
                  <TableHead className="text-right">Dept rank</TableHead>
                  <TableHead className="text-right">College rank</TableHead>
                  <TableHead>Feedback</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.results.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell>
                      {r.name}
                      <div className="text-xs text-muted-foreground">Roll {r.roll_no}</div>
                      {r.stale && <ToneBadge tone="warn">Marks changed</ToneBadge>}
                      {r.missing_papers > 0 && <ToneBadge tone="bad">{r.missing_papers} missing</ToneBadge>}
                    </TableCell>
                    <TableCell>{r.section}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {Number(r.total)} / {Number(r.max_total)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{Number(r.percentage)}</TableCell>
                    <TableCell>{r.grade || '—'}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.dept_rank ?? '—'}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.college_rank ?? '—'}</TableCell>
                    <TableCell className="min-w-64 whitespace-normal">
                      <p className="line-clamp-2 text-muted-foreground">{r.feedback}</p>
                      <Button variant="link" size="sm" className="px-0" onClick={() => setEditing(r)}>
                        <Pencil aria-hidden /> Edit{r.feedback_edited && ' (edited)'}
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {data.results.length === 0 && (
              <p className="py-6 text-center text-muted-foreground">No results have been computed yet.</p>
            )}
          </CardContent>
        </Card>
      )}
      {editing && <FeedbackDialog row={editing} onClose={() => setEditing(null)} />}
    </div>
  )
}
