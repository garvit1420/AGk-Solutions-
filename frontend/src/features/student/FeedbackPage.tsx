import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { AnalysisResultView } from '@/features/analysis/AnalysisResultView'
import { StudyAssistant } from '@/features/student/StudyAssistant'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type { FeedbackDetail, FeedbackRow, Weakness } from '@/types/college'

export function FeedbackPage() {
  const [params, setParams] = useSearchParams()
  const list = useQuery({
    queryKey: ['my-feedback'],
    queryFn: ({ signal }) => apiFetch<{ results: FeedbackRow[] }>('/me/feedback/', { signal }),
  })
  const weaknesses = useQuery({
    queryKey: ['weaknesses'],
    queryFn: ({ signal }) => apiFetch<{ results: Weakness[] }>('/me/weaknesses/', { signal }),
  })
  const selected = Number(params.get('id')) || list.data?.results[0]?.id || null
  const recurring = weaknesses.data?.results.filter((w) => w.times_seen > 1) ?? []

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Feedback"
        description="Feedback your teachers have released, and an AI study assistant."
      />
      <h2 className="text-base font-semibold">Teacher-released feedback</h2>
      <ErrorAlert error={list.error} fallback="Could not load your feedback." />
      {list.isPending && <Skeleton className="h-64 rounded-xl" />}
      {list.data?.results.length === 0 && (
        <Card>
          <CardContent className="py-8 text-center text-muted-foreground">
            Your teachers have not released any feedback yet.
          </CardContent>
        </Card>
      )}
      {(list.data?.results.length ?? 0) > 0 && (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="grid content-start gap-4 lg:col-span-2">
            {selected && <Detail id={selected} />}
          </div>
          <div className="grid content-start gap-4">
            <Card>
              <CardHeader>
                <CardTitle>All feedback</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="grid gap-1">
                  {list.data?.results.map((row) => (
                    <li key={row.id}>
                      <button
                        type="button"
                        onClick={() => setParams({ id: String(row.id) })}
                        aria-current={row.id === selected}
                        className="w-full rounded-lg p-2 text-left hover:bg-muted aria-[current=true]:bg-accent"
                      >
                        <span className="block truncate">
                          {row.subject_name} · {row.exam_name}
                        </span>
                        <span className="block text-xs text-muted-foreground">
                          {formatDateTime(row.released_at)}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Recurring weak topics</CardTitle>
              </CardHeader>
              <CardContent>
                {recurring.length === 0 ? (
                  <p className="text-muted-foreground">Topics that come up as weak more than once appear here.</p>
                ) : (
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
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
      <StudyAssistant />
    </div>
  )
}

function Detail({ id }: { id: number }) {
  const detail = useQuery({
    queryKey: ['my-feedback', id],
    queryFn: ({ signal }) => apiFetch<FeedbackDetail>(`/me/feedback/${id}/`, { signal }),
  })
  const f = detail.data
  if (!f) return detail.isPending ? <Skeleton className="h-64" /> : <ErrorAlert error={detail.error} />
  return (
    <>
      {(f.teacher_note || f.edited) && (
        <Alert>
          <AlertDescription className="text-foreground">
            <strong>From your teacher:</strong> {f.teacher_note || 'Your teacher edited this feedback.'}
          </AlertDescription>
        </Alert>
      )}
      <AnalysisResultView result={f.result_json} />
    </>
  )
}
