import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, RefreshCw, Trash2 } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorAlert, PageHeader, SuccessAlert } from '@/components/common'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useMyFixRequests } from '@/features/teacher/useMyFixRequests'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'

/** Mistakes the principal has asked this teacher to fix. */
export function FixRequestsPage() {
  const queryClient = useQueryClient()
  const requests = useMyFixRequests()
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ['my-fix-requests'] })

  const check = useMutation({
    mutationFn: (id: number) =>
      apiFetch<{ remaining: number; notified: boolean }>(`/fix-requests/${id}/check/`, { method: 'POST' }),
    onSuccess: refresh,
  })
  const remove = useMutation({
    mutationFn: (finding: number) =>
      apiFetch(`/discrepancies/${finding}/remove-entry/`, { method: 'POST' }),
    onSuccess: (_, finding) => {
      const request = requests.data?.results.find((r) => r.items.some((i) => i.id === finding))
      if (request) check.mutate(request.id)
    },
  })

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Fix requests"
        description="Fix each item, then press Check again. The principal is told what you fixed."
      />
      {check.data && (
        <SuccessAlert>
          {check.data.notified
            ? `Checked. The principal has been told. ${check.data.remaining ? `${check.data.remaining} still to fix.` : 'Everything is fixed.'}`
            : `Nothing new is fixed yet: ${check.data.remaining} still to fix.`}
        </SuccessAlert>
      )}
      <ErrorAlert error={requests.error ?? check.error ?? remove.error} />
      {requests.isPending && <Skeleton className="h-32" />}
      {requests.data?.results.length === 0 && (
        <Card>
          <CardContent className="py-8 text-center text-sm text-muted-foreground">
            The principal has not asked you to fix anything.
          </CardContent>
        </Card>
      )}
      {requests.data?.results.map((r) => (
        <Card key={r.id}>
          <CardHeader className="flex flex-wrap items-center gap-3">
            <CardTitle className="text-base">{r.term}</CardTitle>
            <span className="text-xs text-muted-foreground">Sent {formatDateTime(r.sent_at)}</span>
            {r.remaining > 0 && (
              <Button size="sm" className="ml-auto" disabled={check.isPending} onClick={() => check.mutate(r.id)}>
                {check.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <RefreshCw aria-hidden />}
                Check again
              </Button>
            )}
          </CardHeader>
          <CardContent className="grid gap-2 text-sm">
            {r.note && <p className="rounded-md bg-muted p-2">Principal: {r.note}</p>}
            {r.items.length === 0 && <p className="text-emerald-600">Nothing left to fix.</p>}
            {r.items.map((item) => (
              <div key={item.id} className="flex flex-wrap items-center gap-3 rounded-lg border p-3">
                <span className="min-w-0 flex-1">{item.message}</span>
                {item.can_remove ? (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={remove.isPending}
                    onClick={() => {
                      if (window.confirm(`Remove this mark?\n\n${item.message}`)) remove.mutate(item.id)
                    }}
                  >
                    <Trash2 aria-hidden /> Remove wrong entry
                  </Button>
                ) : (
                  item.exam_id && (
                    <Link
                      to={`/teacher/papers/${item.exam_id}`}
                      className={buttonVariants({ size: 'sm', variant: 'outline' })}
                    >
                      Open paper
                    </Link>
                  )
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      ))}
    </div>
  )
}
