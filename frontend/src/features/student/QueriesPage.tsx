import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Proofs, QueryStatusBadge, Timeline } from '@/features/queries/parts'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { openCheckout, type CheckoutOrder } from '@/lib/razorpay'
import type { MyQueryDetail } from '@/types/portal'
import { POLL_MS, useMyQueries } from './useMyQueries'

export function QueriesPage() {
  const queries = useMyQueries(true)
  const [params, setParams] = useSearchParams()
  const open = Number(params.get('open')) || null

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Queries"
        description="Track what you have raised. To raise one, use the row buttons on My results."
      />
      <ErrorAlert error={queries.error} fallback="Could not load your queries." />
      {queries.isPending && <Skeleton className="h-48 rounded-xl" />}
      {queries.data?.results.length === 0 && (
        <Card>
          <CardContent className="py-8 text-center text-muted-foreground">
            You have not raised any query.
          </CardContent>
        </Card>
      )}
      {queries.data?.results.map((q) => (
        <Card key={q.id}>
          <CardContent className="grid gap-3">
            <button
              type="button"
              aria-expanded={open === q.id}
              className="flex w-full items-start justify-between gap-3 text-left"
              onClick={() => setParams(open === q.id ? {} : { open: String(q.id) }, { replace: true })}
            >
              <span className="flex items-start gap-2">
                {open === q.id ? (
                  <ChevronDown className="mt-0.5 size-4 shrink-0" aria-hidden />
                ) : (
                  <ChevronRight className="mt-0.5 size-4 shrink-0" aria-hidden />
                )}
                <span>
                  <span className="block font-medium">
                    {q.kind_label}
                    {q.subject && ` · ${q.subject}`}
                  </span>
                  <span className="block text-xs text-muted-foreground">
                    #{q.id} · {q.category_label} · {formatDateTime(q.created_at)}
                    {q.awaiting_payment && ' · fee not paid'}
                  </span>
                </span>
              </span>
              <QueryStatusBadge status={q.status} />
            </button>
            {open === q.id && <Detail id={q.id} />}
          </CardContent>
        </Card>
      ))}
    </div>
  )
}

function Detail({ id }: { id: number }) {
  const queryClient = useQueryClient()
  const detail = useQuery({
    queryKey: ['my-queries', id],
    queryFn: ({ signal }) => apiFetch<MyQueryDetail>(`/me/queries/${id}/`, { signal }),
    refetchInterval: POLL_MS,
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['my-queries'] })
  const withdraw = useMutation({
    mutationFn: () => apiFetch(`/me/queries/${id}/withdraw/`, { method: 'POST' }),
    onSettled: refresh,
  })
  const pay = useMutation({
    mutationFn: async (checkout: CheckoutOrder) => {
      const paid = await openCheckout(checkout, 'Re-evaluation fee')
      await apiFetch(`/me/queries/${id}/verify/`, {
        method: 'POST',
        body: { payment_id: paid.razorpay_payment_id, signature: paid.razorpay_signature },
      })
    },
    onSettled: refresh,
  })
  const q = detail.data

  if (!q) return detail.isPending ? <Skeleton className="h-24" /> : <ErrorAlert error={detail.error} />
  return (
    <div className="grid gap-4 border-t pt-3">
      <p className="text-sm whitespace-pre-line">{q.description}</p>
      <Proofs proofs={q.proofs} base={`/me/queries/${q.id}`} />
      <Timeline events={q.events} />
      {q.copies.map((copy) => (
        <AnswerSheet key={copy.id} copy={copy} />
      ))}
      <ErrorAlert error={withdraw.error} />
      {pay.error && <p className="text-sm text-destructive">Payment not completed.</p>}
      <div className="flex flex-wrap gap-2">
        {q.checkout && (
          <Button size="sm" disabled={pay.isPending} onClick={() => q.checkout && pay.mutate(q.checkout)}>
            Pay the fee
          </Button>
        )}
        {q.status === 'submitted' && (
          <Button size="sm" variant="outline" disabled={withdraw.isPending} onClick={() => withdraw.mutate()}>
            Withdraw
          </Button>
        )}
      </div>
    </div>
  )
}

/** Page images only: there is no file to download, and each page names its viewer. */
function AnswerSheet({ copy }: { copy: MyQueryDetail['copies'][number] }) {
  return (
    <section className="grid gap-2" aria-label={`Answer sheet, ${copy.paper}`}>
      <h3 className="text-sm font-medium">
        {copy.paper} answer sheet
        <span className="font-normal text-muted-foreground"> · available until {formatDateTime(copy.expires_at)}</span>
      </h3>
      {Array.from({ length: copy.pages }, (_, i) => (
        <img
          key={i}
          src={`/api/me/copies/${copy.id}/pages/${i + 1}/`}
          alt={`Page ${i + 1} of ${copy.pages}`}
          draggable={false}
          onContextMenu={(e) => e.preventDefault()}
          className="w-full max-w-2xl rounded-lg border select-none"
        />
      ))}
    </section>
  )
}
