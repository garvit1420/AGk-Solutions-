import { type FormEvent, type KeyboardEvent, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Download, History, Upload } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { ErrorAlert, PageHeader, SuccessAlert, Textarea } from '@/components/common'
import { UploadBox } from '@/components/UploadBox'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ApiError, apiFetch } from '@/lib/api'
import type { RowError } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { MarkRevision, Roster, RosterRow } from '@/types/college'

/** A typed value that differs from the saved one. A blank box is not a change. */
function isChanged(row: RosterRow, draft: string | undefined) {
  const text = draft?.trim()
  if (!text) return false
  return row.marks === null || Number(text) !== Number(row.marks)
}

function HistoryDrawer({ row, onClose }: { row: RosterRow; onClose: () => void }) {
  const history = useQuery({
    queryKey: ['mark-history', row.mark_id],
    queryFn: ({ signal }) => apiFetch<{ results: MarkRevision[] }>(`/marks/${row.mark_id}/history/`, { signal }),
  })

  return (
    <Dialog open side onClose={onClose} title="Mark history" description={`${row.name} · roll ${row.roll_no}`}>
      <ErrorAlert error={history.error} fallback="Could not load the history." />
      <ol className="grid gap-3">
        {history.data?.results.map((r) => (
          <li key={r.changed_at} className="border-l-2 pl-3 text-sm">
            <div className="font-medium tabular-nums">
              {r.old_marks ?? 'none'} → {r.new_marks ?? 'none'}
            </div>
            <div>{r.reason}</div>
            <div className="text-xs text-muted-foreground">
              {r.changed_by ?? 'Unknown'} · {formatDateTime(r.changed_at)}
            </div>
          </li>
        ))}
      </ol>
      {history.data?.results.length === 0 && (
        <p className="text-sm text-muted-foreground">This mark has not been changed since it was entered.</p>
      )}
    </Dialog>
  )
}

function ReasonDialog({
  rows,
  drafts,
  busy,
  error,
  onClose,
  onConfirm,
}: {
  rows: RosterRow[]
  drafts: Record<number, string>
  busy: boolean
  error: unknown
  onClose: () => void
  onConfirm: (reason: string) => void
}) {
  const [reason, setReason] = useState('')
  const edits = rows.filter((r) => r.mark_id !== null)

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    onConfirm(reason.trim())
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title="Reason for the change"
      description="Changes to saved marks are recorded with your name and reason."
    >
      <form onSubmit={handleSubmit} className="grid gap-4">
        <ul className="max-h-48 overflow-y-auto text-sm">
          {edits.map((r) => (
            <li key={r.student_id} className="flex justify-between gap-3 py-0.5">
              <span className="truncate">{r.name}</span>
              <span className="tabular-nums">
                <span className="text-muted-foreground line-through">{Number(r.marks)}</span> →{' '}
                <strong>{drafts[r.student_id]}</strong>
              </span>
            </li>
          ))}
        </ul>
        <div className="grid gap-1.5">
          <Label htmlFor="reason">Reason (at least 5 characters)</Label>
          <Textarea
            id="reason"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            minLength={5}
            maxLength={200}
            required
          />
        </div>
        <ErrorAlert error={error} fallback="Could not save the change." />
        <Button type="submit" disabled={busy || reason.trim().length < 5}>
          {busy ? 'Saving…' : 'Save change'}
        </Button>
      </form>
    </Dialog>
  )
}

export function MarksEntryPage() {
  const { paperId } = useParams()
  const queryClient = useQueryClient()
  const [drafts, setDrafts] = useState<Record<number, string>>({})
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [pending, setPending] = useState<RosterRow[] | null>(null)
  const [historyFor, setHistoryFor] = useState<RosterRow | null>(null)
  const [rowErrors, setRowErrors] = useState<RowError[]>([])
  const [message, setMessage] = useState('')
  const inputs = useRef<(HTMLInputElement | null)[]>([])

  const roster = useQuery({
    queryKey: ['roster', paperId],
    queryFn: ({ signal }) => apiFetch<Roster>(`/papers/${paperId}/roster/`, { signal }),
  })

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ['roster', paperId] })
    void queryClient.invalidateQueries({ queryKey: ['papers'] })
  }

  const save = useMutation({
    mutationFn: async ({ rows, reason, single }: { rows: RosterRow[]; reason?: string; single: boolean }) => {
      const [first] = rows
      if (!first) return rows
      const typed = (row: RosterRow) => (drafts[row.student_id] ?? '').trim()
      // One saved mark is edited in place; anything else goes through the row endpoints.
      if (single && first.mark_id !== null) {
        await apiFetch(`/marks/${first.mark_id}/`, {
          method: 'PATCH',
          body: { marks: typed(first), reason },
        })
      } else if (single) {
        await apiFetch(`/papers/${paperId}/marks/`, {
          method: 'POST',
          body: { student_id: first.student_id, marks: typed(first) },
        })
      } else {
        await apiFetch(`/papers/${paperId}/marks/bulk/`, {
          method: 'POST',
          body: {
            rows: rows.map((r) => ({ student_id: r.student_id, marks: typed(r) })),
            reason,
          },
        })
      }
      return rows
    },
    onMutate: () => {
      setRowErrors([])
      setMessage('')
    },
    onSuccess: async (rows) => {
      await queryClient.invalidateQueries({ queryKey: ['roster', paperId] })
      refresh()
      setDrafts((current) => {
        const next = { ...current }
        for (const r of rows) delete next[r.student_id]
        return next
      })
      setPicked(new Set())
      setPending(null)
      setMessage(rows.length === 1 ? `Saved marks for ${rows[0]?.name}.` : `Saved ${rows.length} rows.`)
    },
    onError: (error) => {
      if (error instanceof ApiError) setRowErrors(error.rowErrors)
    },
  })

  const data = roster.data
  if (!data) {
    return roster.isPending ? (
      <Skeleton className="h-96 rounded-xl" />
    ) : (
      <ErrorAlert error={roster.error} fallback="Could not load this paper." />
    )
  }

  const { paper, rows } = data
  const changed = rows.filter((r) => isChanged(r, drafts[r.student_id]))
  const bulk = picked.size > 0 ? changed.filter((r) => picked.has(r.student_id)) : changed
  const errorFor = new Map(rowErrors.map((e) => [e.student_id, e.message]))

  function request(target: RosterRow[]) {
    save.reset()
    // Changing an existing mark needs a reason; entering a new one does not.
    if (target.some((r) => r.mark_id !== null)) setPending(target)
    else save.mutate({ rows: target, single: target.length === 1 })
  }

  function handleKey(event: KeyboardEvent, index: number) {
    if (event.key !== 'Enter') return
    event.preventDefault()
    const next = inputs.current[index + 1]
    next?.focus()
    next?.select()
  }

  function toggle(id: number) {
    setPicked((current) => {
      const next = new Set(current)
      if (!next.delete(id)) next.add(id)
      return next
    })
  }

  return (
    <div className="grid gap-6">
      <Link to="/teacher" className="flex w-fit items-center gap-1.5 text-sm text-muted-foreground hover:underline">
        <ArrowLeft className="size-4" aria-hidden /> My subjects
      </Link>
      <PageHeader
        title={`${paper.subject} · ${paper.exam_name}`}
        description={`${paper.section} · ${paper.term} · maximum ${Number(paper.max_marks)} marks`}
        actions={
          <a className={buttonVariants({ variant: 'outline' })} href={`/api/papers/${paper.id}/template/`} download>
            <Download aria-hidden /> Excel template
          </a>
        }
      />

      {paper.locked ? (
        <p className="text-sm text-muted-foreground">These marks are published and can no longer be changed.</p>
      ) : (
        <UploadBox<{ saved: unknown[] }>
          label="Upload filled template"
          hint="Nothing is saved if any row is invalid."
          icon={Upload}
          upload={(file) => {
            const form = new FormData()
            form.set('file', file)
            return apiFetch(`/papers/${paper.id}/upload/`, { method: 'POST', body: form })
          }}
          onSuccess={(r) => {
            setMessage(`Imported ${r.saved.length} rows.`)
            refresh()
          }}
        />
      )}

      {message && <SuccessAlert>{message}</SuccessAlert>}
      {!pending && <ErrorAlert error={save.error} fallback="Could not save the marks." />}

      <Card>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-8">
                  <input
                    type="checkbox"
                    aria-label="Select all students"
                    checked={rows.length > 0 && picked.size === rows.length}
                    onChange={(e) => setPicked(new Set(e.target.checked ? rows.map((r) => r.student_id) : []))}
                  />
                </TableHead>
                <TableHead className="hidden sm:table-cell">Roll</TableHead>
                <TableHead>Student</TableHead>
                <TableHead>Marks</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row, i) => {
                const error = errorFor.get(row.student_id)
                const dirty = isChanged(row, drafts[row.student_id])
                return (
                  <TableRow key={row.student_id} className={cn(error && 'bg-destructive/10')}>
                    <TableCell>
                      <input
                        type="checkbox"
                        aria-label={`Select ${row.name}`}
                        checked={picked.has(row.student_id)}
                        onChange={() => toggle(row.student_id)}
                      />
                    </TableCell>
                    <TableCell className="hidden tabular-nums sm:table-cell">{row.roll_no}</TableCell>
                    <TableCell className="whitespace-normal">
                      {row.name}
                      <div className="text-xs text-muted-foreground sm:hidden">Roll {row.roll_no}</div>
                      {error && <div className="text-xs text-destructive">{error}</div>}
                    </TableCell>
                    <TableCell>
                      <Input
                        ref={(node: HTMLInputElement | null) => {
                          inputs.current[i] = node
                        }}
                        className={cn('w-20 tabular-nums', dirty && 'border-primary')}
                        inputMode="decimal"
                        aria-label={`Marks for ${row.name}`}
                        aria-invalid={!!error}
                        disabled={paper.locked}
                        value={drafts[row.student_id] ?? (row.marks === null ? '' : String(Number(row.marks)))}
                        onChange={(e) => setDrafts({ ...drafts, [row.student_id]: e.target.value })}
                        onKeyDown={(e) => handleKey(e, i)}
                      />
                    </TableCell>
                    <TableCell className="text-right">
                      {row.mark_id !== null && (
                        <Button variant="ghost" size="sm" onClick={() => setHistoryFor(row)}>
                          <History aria-hidden />
                          <span className="sr-only sm:not-sr-only">History{row.revisions > 0 && ` (${row.revisions})`}</span>
                        </Button>
                      )}
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={!dirty || save.isPending || paper.locked}
                        onClick={() => request([row])}
                      >
                        Save<span className="sr-only sm:not-sr-only">&nbsp;row</span>
                      </Button>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <div className="sticky bottom-0 flex items-center justify-between gap-3 border-t bg-background py-3">
        <span className="text-sm text-muted-foreground">
          {rows.filter((r) => r.marks !== null).length} of {rows.length} marked · {changed.length} unsaved
        </span>
        <Button disabled={!bulk.length || save.isPending || paper.locked} onClick={() => request(bulk)}>
          {picked.size > 0 ? `Save selected (${bulk.length})` : 'Save all changed'}
        </Button>
      </div>

      {pending && (
        <ReasonDialog
          rows={pending}
          drafts={drafts}
          busy={save.isPending}
          error={save.error}
          onClose={() => setPending(null)}
          onConfirm={(reason) => save.mutate({ rows: pending, reason, single: pending.length === 1 })}
        />
      )}
      {historyFor && <HistoryDrawer row={historyFor} onClose={() => setHistoryFor(null)} />}
    </div>
  )
}
