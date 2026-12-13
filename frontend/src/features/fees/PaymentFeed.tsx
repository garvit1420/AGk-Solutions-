import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { BadgeCheck, Wallet } from 'lucide-react'

import { ErrorAlert, ToneBadge } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { apiFetch } from '@/lib/api'
import { formatDateTime, formatMoney } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { ReceiptFeed } from '@/types/api'

const REFRESH_MS = 15_000

/**
 * The newest fee payments, refreshed every few seconds while the page is open,
 * so the principal sees "this student's fees are paid" without reloading.
 *
 * Payments that arrive after the page opened are marked "New".
 */
export function PaymentFeed({ limit = 8 }: { limit?: number }) {
  const feed = useQuery({
    queryKey: ['fee-receipts', limit],
    queryFn: ({ signal }) => apiFetch<ReceiptFeed>('/fees/receipts/', { signal, query: { limit } }),
    refetchInterval: REFRESH_MS,
  })

  // The payments already there when the page opened. Anything not in this set
  // arrived since. Set once, during render, from the first response.
  const [seen, setSeen] = useState<Set<number> | null>(null)
  if (seen === null && feed.data) setSeen(new Set(feed.data.results.map((r) => r.id)))

  const data = feed.data

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Wallet className="size-4 text-muted-foreground" aria-hidden />
          Fee payments
          <span className="ml-1 inline-flex items-center gap-1.5 text-xs font-normal text-muted-foreground">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-500 opacity-60" />
              <span className="relative inline-flex size-2 rounded-full bg-emerald-500" />
            </span>
            Live
          </span>
        </CardTitle>
        <CardDescription>
          {data
            ? data.today.count > 0
              ? `${data.today.count} payment${data.today.count === 1 ? '' : 's'} today · ${formatMoney(data.today.total)} received`
              : 'No payments yet today'
            : 'Loading…'}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ErrorAlert error={feed.error} fallback="Could not load payments." />
        {feed.isPending && <Skeleton className="h-24 w-full" />}
        {data && data.results.length === 0 && (
          <p className="py-6 text-center text-sm text-muted-foreground">
            No payments recorded yet. When a student pays through the portal it appears here within seconds.
          </p>
        )}
        {data && data.results.length > 0 && (
          <ul className="divide-y">
            {data.results.map((r) => {
              const isNew = seen !== null && !seen.has(r.id)
              return (
                <li
                  key={r.id}
                  className={cn('flex flex-wrap items-center gap-x-4 gap-y-1 py-2.5', isNew && 'rounded-lg bg-emerald-50/60 px-2 dark:bg-emerald-950/30')}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-medium">{r.student}</span>
                      <span className="text-xs text-muted-foreground">{r.section}</span>
                      {isNew && <Badge>New</Badge>}
                      {r.is_demo && <Badge variant="outline">Demo</Badge>}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      Paid {formatMoney(r.amount)} · {r.mode_label}
                      {r.reference ? ` · ${r.reference}` : ''} · {formatDateTime(r.paid_at)}
                    </div>
                  </div>
                  {r.fully_paid ? (
                    <ToneBadge tone="good">
                      <BadgeCheck className="size-3" aria-hidden /> Fees fully paid
                    </ToneBadge>
                  ) : (
                    <ToneBadge tone="warn">{formatMoney(r.balance_after)} still due</ToneBadge>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
