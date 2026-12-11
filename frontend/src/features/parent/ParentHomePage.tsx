import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BadgeCheck, CreditCard, FileText, FlaskConical, Loader2, Lock } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorAlert, PageHeader, ToneBadge } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { apiFetch } from '@/lib/api'
import { formatDate, formatDateTime, formatMoney } from '@/lib/format'
import type { ParentChild, ParentDemand, ParentOverview, ParentResult, Receipt } from '@/types/api'

const DEMAND_TONE = { paid: 'good', partial: 'warn', unpaid: 'neutral', overdue: 'bad' } as const
const DEMAND_LABEL = { paid: 'Paid', partial: 'Part paid', unpaid: 'Due', overdue: 'Overdue' } as const

export function ParentHomePage() {
  const user = useCurrentUser()
  const overview = useQuery({
    queryKey: ['parent-children'],
    queryFn: ({ signal }) => apiFetch<ParentOverview>('/parent/children/', { signal }),
  })
  const data = overview.data

  return (
    <div className="grid gap-5">
      <PageHeader
        title={`Welcome, ${user.full_name || 'Parent'}`}
        description={data ? `${data.school}${data.academic_year ? ` · Session ${data.academic_year}` : ''}` : 'Loading…'}
      />
      <ErrorAlert error={overview.error} fallback="Could not load your children's fees." />

      {data?.gateway.simulated && (
        <Alert>
          <FlaskConical aria-hidden />
          <AlertDescription>
            <strong>Demo payments.</strong> This school is in demo mode: paying here records the payment
            but no real money is charged.
          </AlertDescription>
        </Alert>
      )}

      {overview.isPending && <Skeleton className="h-64 w-full rounded-xl" />}

      {data && data.children.length === 0 && (
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            No student is linked to this login yet. Please contact the school office.
          </CardContent>
        </Card>
      )}

      {data?.children.map((child) => (
        <ChildCard key={child.student_id} child={child} />
      ))}
    </div>
  )
}

function ChildCard({ child }: { child: ParentChild }) {
  const outstanding = Number(child.outstanding)
  const settled = child.enrolment_id !== null && outstanding <= 0 && Number(child.due) > 0
  // Held here, not in the pay panel: paying everything removes the panel, and
  // the confirmation must outlive it.
  const [paid, setPaid] = useState<Receipt | null>(null)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {child.name}
          {settled && (
            <ToneBadge tone="good">
              <BadgeCheck className="size-3" aria-hidden /> All fees paid
            </ToneBadge>
          )}
        </CardTitle>
        <CardDescription>
          {child.section ? `${child.section} · Roll ${child.roll_number} · ` : ''}
          Admission no. {child.admission_number}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5">
        {child.enrolment_id === null ? (
          <p className="text-sm text-muted-foreground">
            Not enrolled in the current session, so there are no fees to pay.
          </p>
        ) : (
          <>
            {paid && <PaidNotice receipt={paid} />}
            <div className="grid grid-cols-3 gap-3">
              <Figure label="Total fees" value={formatMoney(child.due)} />
              <Figure label="Paid" value={formatMoney(child.paid)} tone="good" />
              <Figure label="To pay" value={formatMoney(child.outstanding)} tone={outstanding > 0 ? 'bad' : 'good'} />
            </div>

            {child.eligibility.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="text-muted-foreground">Exam status:</span>
                {child.eligibility.map((e) => (
                  <ToneBadge key={e.term} tone={e.may_sit_exam ? (e.decision === 'eligible' ? 'good' : 'warn') : 'bad'}>
                    {e.term}: {e.label}
                    {e.overridden ? ' (allowed by principal)' : ''}
                  </ToneBadge>
                ))}
              </div>
            )}

            <ResultsSection results={child.results} />
            <DemandsTable demands={child.demands} />
            {outstanding > 0 && (
              <PayPanel key={child.outstanding} child={child} onStart={() => setPaid(null)} onPaid={setPaid} />
            )}
            <ReceiptList receipts={child.receipts} />
          </>
        )}
      </CardContent>
    </Card>
  )
}

function Figure({ label, value, tone }: { label: string; value: string; tone?: 'good' | 'bad' }) {
  return (
    <div className="rounded-lg border px-3 py-2.5">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div
        className={
          tone === 'bad'
            ? 'text-lg font-semibold text-red-600 tabular-nums'
            : tone === 'good'
              ? 'text-lg font-semibold text-emerald-700 tabular-nums dark:text-emerald-400'
              : 'text-lg font-semibold tabular-nums'
        }
      >
        {value}
      </div>
    </div>
  )
}

function DemandsTable({ demands }: { demands: ParentDemand[] }) {
  if (demands.length === 0) return null
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Fee</TableHead>
          <TableHead className="hidden sm:table-cell">Due date</TableHead>
          <TableHead className="text-right">Amount</TableHead>
          <TableHead className="text-right">Left to pay</TableHead>
          <TableHead className="text-right">Status</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {demands.map((d) => (
          <TableRow key={d.id}>
            <TableCell className="font-medium">{d.label}</TableCell>
            <TableCell className="hidden sm:table-cell">{formatDate(d.due_date)}</TableCell>
            <TableCell className="text-right tabular-nums">{formatMoney(d.amount_due)}</TableCell>
            <TableCell className="text-right tabular-nums">{formatMoney(d.outstanding)}</TableCell>
            <TableCell className="text-right">
              <ToneBadge tone={DEMAND_TONE[d.status]}>{DEMAND_LABEL[d.status]}</ToneBadge>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

const OUTCOME_TONE: Record<string, 'good' | 'warn' | 'bad'> = {
  pass: 'good',
  promoted: 'good',
  incomplete: 'warn',
  compartment: 'warn',
  fail: 'bad',
  detained: 'bad',
}

function ResultsSection({ results }: { results: ParentResult[] }) {
  return (
    <div className="grid gap-2">
      <h3 className="flex items-center gap-2 text-sm font-medium">
        <FileText className="size-4 text-muted-foreground" aria-hidden /> Results & marksheets
      </h3>
      {results.length === 0 ? (
        <p className="rounded-lg border px-3 py-3 text-sm text-muted-foreground">
          No result has been published yet. Marksheets appear here as soon as the school publishes them.
        </p>
      ) : (
        <ul className="divide-y rounded-lg border text-sm">
          {results.map((r) => (
            <li key={`${r.kind}-${r.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2.5">
              <div className="min-w-0 flex-1">
                <div className="font-medium">{r.title}</div>
                {r.held ? (
                  <div className="text-xs text-muted-foreground">
                    On hold{r.note ? `: ${r.note}` : ''}. The school will release it once this is cleared.
                  </div>
                ) : (
                  <div className="text-xs text-muted-foreground">
                    {r.percent}% · Grade {r.grade}
                    {r.note ? ` · ${r.note}` : ''}
                  </div>
                )}
              </div>
              {r.held ? (
                <ToneBadge tone="warn">
                  <Lock className="size-3" aria-hidden /> Withheld
                </ToneBadge>
              ) : (
                <>
                  <ToneBadge tone={OUTCOME_TONE[r.outcome ?? ''] ?? 'neutral'}>
                    {r.outcome_label}
                  </ToneBadge>
                  <Link
                    to={r.kind === 'term' ? `/print/report-card/${r.id}` : `/print/annual-card/${r.id}`}
                    className="text-sm font-medium text-primary hover:underline"
                  >
                    View marksheet
                  </Link>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function PaidNotice({ receipt }: { receipt: Receipt }) {
  return (
    <Alert>
      <BadgeCheck aria-hidden className="text-emerald-600" />
      <AlertDescription className="text-foreground">
        Payment of <strong>{formatMoney(receipt.amount)}</strong> received. Reference{' '}
        <span className="font-mono text-xs">{receipt.reference}</span>.{' '}
        {receipt.fully_paid
          ? 'All fees are now paid.'
          : `${formatMoney(receipt.balance_after)} is still to pay.`}
      </AlertDescription>
    </Alert>
  )
}

function PayPanel({
  child,
  onStart,
  onPaid,
}: {
  child: ParentChild
  onStart: () => void
  onPaid: (receipt: Receipt) => void
}) {
  const queryClient = useQueryClient()
  const outstanding = Number(child.outstanding)
  const [amount, setAmount] = useState(String(outstanding))

  const value = Number(amount)
  const valid = Number.isFinite(value) && value >= 0.01 && value <= outstanding + 1e-9

  const pay = useMutation({
    mutationFn: () =>
      apiFetch<Receipt>('/parent/pay/', {
        method: 'POST',
        body: { enrolment: child.enrolment_id, amount: value.toFixed(2) },
      }),
    onSuccess: (receipt) => {
      onPaid(receipt)
      void queryClient.invalidateQueries({ queryKey: ['parent-children'] })
    },
  })

  return (
    <div className="grid gap-3 rounded-lg border bg-muted/30 p-4">
      <ErrorAlert error={pay.error} fallback="The payment could not be completed. You have not been charged." />
      <div className="flex flex-wrap items-end gap-3">
        <div className="grid gap-1.5">
          <Label htmlFor={`amount-${child.student_id}`}>Amount to pay (₹)</Label>
          <Input
            id={`amount-${child.student_id}`}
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
        <Button
          className="h-10"
          disabled={!valid || pay.isPending}
          onClick={() => {
            onStart()
            pay.mutate()
          }}
        >
          {pay.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <CreditCard aria-hidden />}
          Pay {valid ? formatMoney(value) : ''}
        </Button>
        {value !== outstanding && (
          <Button variant="ghost" className="h-10" onClick={() => setAmount(String(outstanding))}>
            Pay full {formatMoney(outstanding)}
          </Button>
        )}
      </div>
      {!valid && amount !== '' && (
        <p className="text-xs text-destructive">Enter an amount between ₹0.01 and {formatMoney(outstanding)}.</p>
      )}
    </div>
  )
}

function ReceiptList({ receipts }: { receipts: Receipt[] }) {
  if (receipts.length === 0) return null
  return (
    <div className="grid gap-2">
      <h3 className="text-sm font-medium">Payments made</h3>
      <ul className="divide-y rounded-lg border text-sm">
        {receipts.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
            <div>
              <span className="font-medium tabular-nums">{formatMoney(r.amount)}</span>{' '}
              <span className="text-muted-foreground">
                · {r.mode_label}
                {r.reference ? ` · ${r.reference}` : ''}
              </span>
            </div>
            <span className="text-xs text-muted-foreground">{formatDateTime(r.paid_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
