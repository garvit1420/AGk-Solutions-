import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Send } from 'lucide-react'

import { ErrorAlert } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type { FixRequest, TeacherBlockerRow } from '@/types/api'

/** The principal's list of who has blockers to fix, with a button to tell each one. */
export function TeacherBlockers({
  termId,
  semester,
  branch,
}: {
  termId: number
  semester: string
  branch: string
}) {
  const queryClient = useQueryClient()
  const [note, setNote] = useState('')
  // Refreshed in the background so a teacher's answer shows up by itself.
  const rows = useQuery({
    queryKey: ['fix-requests', termId, semester, branch],
    queryFn: ({ signal }) =>
      apiFetch<{ results: TeacherBlockerRow[] }>('/fix-requests/', {
        signal,
        query: { term: termId, semester, department: branch },
      }),
    refetchInterval: 30_000,
  })
  const send = useMutation({
    mutationFn: (teacher: number) =>
      apiFetch<FixRequest>('/fix-requests/', { method: 'POST', body: { term: termId, teacher, note } }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['fix-requests'] }),
  })

  if (!rows.data?.results.length) return <ErrorAlert error={rows.error} />
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Blockers by teacher</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        <Input
          aria-label="Message to the teacher"
          placeholder="Message to send along (optional), e.g. Please fix by Friday"
          maxLength={300}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <ErrorAlert error={send.error} />
        <ul className="grid divide-y">
          {rows.data.results.map((r) => (
            <li key={r.teacher_id ?? 0} className="flex flex-wrap items-center gap-3 py-2 text-sm">
              <span className="font-medium">{r.teacher}</span>
              <span className="text-red-600 tabular-nums">
                {r.open} blocker{r.open === 1 ? '' : 's'}
              </span>
              <span className="text-xs text-muted-foreground">
                {r.teacher_id === null
                  ? 'No teacher is assigned to these subjects.'
                  : r.request &&
                    (r.request.responded_at
                      ? `Fixed ${r.request.fixed} of ${r.request.asked} · ${formatDateTime(r.request.responded_at)}`
                      : `Notified ${formatDateTime(r.request.sent_at)}, no answer yet`)}
              </span>
              {r.teacher_id !== null && (
                <Button
                  size="sm"
                  variant="outline"
                  className="ml-auto"
                  disabled={send.isPending}
                  onClick={() => send.mutate(r.teacher_id!)}
                >
                  {send.isPending && send.variables === r.teacher_id ? (
                    <Loader2 className="animate-spin" aria-hidden />
                  ) : (
                    <Send aria-hidden />
                  )}
                  {r.request ? 'Notify again' : 'Notify'}
                </Button>
              )}
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}
