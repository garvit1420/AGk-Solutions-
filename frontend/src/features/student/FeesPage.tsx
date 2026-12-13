import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BadgeCheck, CreditCard, Download, FlaskConical, Loader2 } from 'lucide-react'
import { Navigate } from 'react-router'

import { ErrorAlert, PageHeader, ToneBadge } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { ApiError, apiFetch } from '@/lib/api'
import { formatDate, formatDateTime, formatMoney } from '@/lib/format'
import { openCheckout, type CheckoutOrder, type CheckoutResult } from '@/lib/razorpay'
import type { Receipt } from '@/types/api'
import type { MyFees } from '@/types/portal'

const TONE = { paid: 'good', partial: 'warn', unpaid: 'neutral', overdue: 'bad' } as const
const LABEL = { paid: 'Paid', partial: 'Part paid', unpaid: 'Due', overdue: 'Overdue' } as const
const NOT_CONFIRMED =
  'We could not confirm your payment. If money was deducted it will be confirmed automatically.'

export function FeesPage() {
  const { features } = useCurrentUser()
  const fees = useQuery({
    queryKey: ['my-fees'],
    queryFn: ({ signal }) => apiFetch<MyFees>('/me/fees/', { signal }),
    enabled: features.fees,
  })
  const [paid, setPaid] = useState<Receipt | null>(null)
  if (!features.fees) return <Navigate to="/student" replace />
  const data = fees.data

  return (
    <div className="grid gap-5">
      <PageHeader title="Fees" />
      {data?.gateway.simulated && (
        <Alert>
          <FlaskConical aria-hidden />
          <AlertDescription>
            <strong>Demo payments.</strong> Paying here records the payment but no real money moves.
          </AlertDescription>
        </Alert>
      )}
      {data?.gateway.is_test && (
        <Alert>
          <FlaskConical aria-hidden />
          <AlertDescription>
            <strong>Test mode: no real money.</strong> Use Razorpay test payment details only.
          </AlertDescription>
        </Alert>
      )}
      <ErrorAlert error={fees.error} fallback="Could not load your fees." />
      {fees.isPending && <Skeleton className="h-72 rounded-xl" />}

      {paid && (
        <Alert>
          <BadgeCheck aria-hidden />
          <AlertDescription className="text-foreground">
            Payment of <strong>{formatMoney(paid.amount)}</strong> received. Reference{' '}
            <span className="font-mono text-xs">{paid.reference}</span>.
          </AlertDescription>
        </Alert>
      )}

      {data && (
        <>
          <Card>
            <CardContent className="grid gap-4">
              <div>
                <div className="text-sm text-muted-foreground">Outstanding</div>
                <div className="mt-1 text-2xl font-semibold tabular-nums">
                  {formatMoney(data.outstanding_paise / 100)}
                </div>
              </div>
              {data.outstanding_paise > 0 ? (
                <PayPanel key={data.outstanding_paise} fees={data} onStart={() => setPaid(null)} onPaid={setPaid} />
              ) : (
                <p className="text-sm text-muted-foreground">Nothing is due.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Fee details</CardTitle>
            </CardHeader>
            <CardContent>
              {data.demands.length === 0 ? (
                <p className="text-sm text-muted-foreground">No fees have been billed this session.</p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Fee</TableHead>
                      <TableHead>Due date</TableHead>
                      <TableHead className="text-right">Amount</TableHead>
                      <TableHead className="text-right">Left to pay</TableHead>
                      <TableHead className="text-right">Status</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.demands.map((d) => (
                      <TableRow key={d.id}>
                        <TableCell className="font-medium">{d.label}</TableCell>
                        <TableCell>{formatDate(d.due_date)}</TableCell>
                        <TableCell className="text-right tabular-nums">{formatMoney(d.amount)}</TableCell>
                        <TableCell className="text-right tabular-nums">{formatMoney(d.outstanding)}</TableCell>
                        <TableCell className="text-right">
                          <ToneBadge tone={TONE[d.status]}>{LABEL[d.status]}</ToneBadge>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Receipts</CardTitle>
            </CardHeader>
            <CardContent>
              {data.receipts.length === 0 ? (
                <p className="text-sm text-muted-foreground">No payments made yet.</p>
              ) : (
                <ul className="divide-y text-sm">
                  {data.receipts.map((r) => (
                    <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <div>
                        <div className="font-medium tabular-nums">{formatMoney(r.amount)}</div>
                        <div className="text-xs text-muted-foreground">
                          {formatDateTime(r.paid_at)} · {r.reference}
                        </div>
                      </div>
                      <a
                        href={`/api/me/fees/receipts/${r.id}/pdf/`}
                        download
                        className={buttonVariants({ variant: 'outline', size: 'sm' })}
                      >
                        <Download aria-hidden /> PDF
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

function PayPanel({
  fees,
  onStart,
  onPaid,
}: {
  fees: MyFees
  onStart: () => void
  onPaid: (receipt: Receipt) => void
}) {
  const queryClient = useQueryClient()
  const outstanding = fees.outstanding_paise / 100
  const [amount, setAmount] = useState(String(outstanding))
  const paise = Math.round(Number(amount) * 100)
  const valid = Number.isFinite(paise) && paise >= 1 && paise <= fees.outstanding_paise

  const pay = useMutation({
    mutationFn: async () => {
      const started = await apiFetch<{ receipt: Receipt } | { checkout: CheckoutOrder }>('/me/fees/pay/', {
        method: 'POST',
        body: { amount: paise },
      })
      if ('receipt' in started) return started.receipt // demo gateway: already recorded
      let result: CheckoutResult
      try {
        result = await openCheckout(started.checkout, 'College fees')
      } catch (error) {
        const reason = error instanceof Error ? error.message : ''
        throw new Error(`Payment not completed. ${reason}`.trim())
      }
      try {
        const verified = await apiFetch<{ receipt: Receipt }>('/me/fees/verify/', {
          method: 'POST',
          body: {
            order_id: result.razorpay_order_id,
            payment_id: result.razorpay_payment_id,
            signature: result.razorpay_signature,
          },
        })
        return verified.receipt
      } catch {
        throw new Error(NOT_CONFIRMED)
      }
    },
    onSuccess: onPaid,
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['my-fees'] }),
  })

  return (
    <div className="grid gap-3">
      {pay.error && (
        <Alert variant="destructive">
          <AlertDescription>
            {pay.error instanceof ApiError ? pay.error.detail : pay.error.message}
          </AlertDescription>
        </Alert>
      )}
      <div className="flex flex-wrap items-end gap-3">
        {fees.allow_partial && (
          <div className="grid gap-1.5">
            <Label htmlFor="fee-amount">Amount to pay (₹)</Label>
            <Input
              id="fee-amount"
              type="number"
              inputMode="decimal"
              min="0.01"
              max={outstanding}
              step="0.01"
              className="h-10 w-40"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </div>
        )}
        <Button
          className="h-10"
          disabled={!valid || pay.isPending}
          onClick={() => {
            onStart()
            pay.mutate()
          }}
        >
          {pay.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <CreditCard aria-hidden />}
          {fees.gateway.simulated ? 'Pay (demo)' : 'Pay with Razorpay'} {valid ? formatMoney(paise / 100) : ''}
        </Button>
      </div>
      {!valid && amount !== '' && (
        <p className="text-xs text-destructive">
          Enter an amount between ₹0.01 and {formatMoney(outstanding)}.
        </p>
      )}
    </div>
  )
}
