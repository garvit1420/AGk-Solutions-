import { type ReactNode, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Calculator, Mail, ShieldCheck, Upload, Wallet } from 'lucide-react'

import {
  ErrorAlert,
  PageHeader,
  Select,
  SuccessAlert,
  Textarea,
  ToneBadge,
} from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useSections } from '@/features/school/queries'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import { formatRupees } from '@/lib/format'
import type { FeeRow, FeeStatus, UploadResponse } from '@/types/api'
import { UploadBox } from '@/components/UploadBox'
import { PaymentFeed } from './PaymentFeed'

export function FeesPage() {
  const user = useCurrentUser()
  const { termId, term } = useTerm()
  const queryClient = useQueryClient()
  const sections = useSections()
  const [section, setSection] = useState('')
  const [decision, setDecision] = useState('')
  const [notice, setNotice] = useState<string | null>(null)

  const fees = useQuery({
    queryKey: ['fees', termId, section, decision],
    queryFn: ({ signal }) =>
      apiFetch<FeeStatus>('/fees/', { signal, query: { term: termId, section, decision } }),
  })

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['fees'] })
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
  }

  const compute = useMutation({
    mutationFn: () =>
      apiFetch<{ computed: number }>('/fees/eligibility/compute/', { method: 'POST', body: { term: termId } }),
    onSuccess: (r) => {
      setNotice(`Eligibility computed for ${r.computed} students.`)
      refresh()
    },
  })
  const remind = useMutation({
    mutationFn: () =>
      apiFetch<{ sent: number; skipped_no_email: number }>('/fees/reminders/', {
        method: 'POST',
        body: { term: termId },
      }),
    onSuccess: (r) =>
      setNotice(
        `Reminder emails sent to ${r.sent} guardians. ${r.skipped_no_email} have no email on record.`,
      ),
  })

  const counts = fees.data?.counts
  const canOverride = user.role === 'principal'

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Fees & exam eligibility"
        description={`Who may sit ${term.name} exams. Senior students with dues are blocked; younger students still sit the exam but their report card is withheld (RTE Act).`}
        actions={
          <>
            <Button variant="outline" onClick={() => remind.mutate()} disabled={remind.isPending}>
              <Mail aria-hidden /> Send reminders
            </Button>
            <Button onClick={() => compute.mutate()} disabled={compute.isPending}>
              <Calculator aria-hidden /> Compute eligibility
            </Button>
          </>
        }
      />
      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={compute.error ?? remind.error} />

      <PaymentFeed limit={6} />

      {fees.data && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Mini label="Fees collected" value={`${formatRupees(fees.data.totals.paid)} / ${formatRupees(fees.data.totals.due)}`} />
          <Mini label="Students with dues" value={fees.data.totals.students_with_dues} />
          <Mini label="Blocked" value={counts?.blocked ?? 0} tone="bad" />
          <Mini label="Report card withheld" value={counts?.result_withheld ?? 0} tone="warn" />
          <Mini label="Overridden by principal" value={counts?.overridden ?? 0} tone="info" />
        </div>
      )}

      <Card className="py-4">
        <CardContent className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">
            Section
            <Select value={section} onChange={(e) => setSection(e.target.value)}>
              <option value="">All sections</option>
              {sections.data?.results.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.class_name} - {s.name}
                </option>
              ))}
            </Select>
          </label>
          <label className="grid gap-1 text-sm">
            Eligibility
            <Select value={decision} onChange={(e) => setDecision(e.target.value)}>
              <option value="">Everyone</option>
              <option value="blocked">Blocked</option>
              <option value="result_withheld">Report card withheld</option>
              <option value="overridden">Overridden</option>
              <option value="eligible">Eligible</option>
            </Select>
          </label>
          <div className="ml-auto w-full md:w-96">
            <UploadBox
              label="Upload fee payments"
              hint="Columns: Admission No, Amount, Reference, Mode (cash / upi / cheque / bank_transfer)"
              icon={Upload}
              upload={(file) => {
                const form = new FormData()
                form.append('file', file)
                form.append('term', String(termId))
                return apiFetch<UploadResponse>('/fees/upload/', { method: 'POST', body: form })
              }}
              onSuccess={(r) => {
                setNotice(`Recorded ${r.rows_imported} payments.`)
                refresh()
              }}
            />
          </div>
        </CardContent>
      </Card>

      <ErrorAlert error={fees.error} fallback="Could not load fees." />
      <Card className="py-0">
        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Student</TableHead>
                <TableHead>Section</TableHead>
                <TableHead className="text-right">Due</TableHead>
                <TableHead className="text-right">Paid</TableHead>
                <TableHead className="text-right">Outstanding</TableHead>
                <TableHead>Eligibility</TableHead>
                <TableHead className="pr-4 text-right">Action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {fees.isPending &&
                Array.from({ length: 8 }, (_, i) => (
                  <TableRow key={i}>
                    <TableCell colSpan={7} className="px-4">
                      <Skeleton className="h-5" />
                    </TableCell>
                  </TableRow>
                ))}
              {fees.data?.results.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                    No students match these filters.
                  </TableCell>
                </TableRow>
              )}
              {fees.data?.results.map((row) => (
                <FeeTableRow
                  key={row.enrolment_id}
                  row={row}
                  termId={termId}
                  canOverride={canOverride}
                  onChanged={(message) => {
                    setNotice(message)
                    refresh()
                  }}
                />
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}

function Mini({ label, value, tone }: { label: string; value: ReactNode; tone?: 'bad' | 'warn' | 'info' }) {
  const color =
    tone === 'bad' ? 'text-red-600' : tone === 'warn' ? 'text-amber-600' : tone === 'info' ? 'text-sky-600' : ''
  return (
    <Card className="gap-1 py-3">
      <CardContent className="px-4">
        <div className="text-xs text-muted-foreground">{label}</div>
        <div className={`text-lg font-semibold tabular-nums ${color}`}>{value}</div>
      </CardContent>
    </Card>
  )
}

function decisionBadge(row: FeeRow) {
  if (row.overridden) return <ToneBadge tone="info">Overridden</ToneBadge>
  switch (row.decision) {
    case 'eligible':
      return <ToneBadge tone="good">Eligible</ToneBadge>
    case 'blocked':
      return <ToneBadge tone="bad">Blocked</ToneBadge>
    case 'result_withheld':
      return <ToneBadge tone="warn">Card withheld</ToneBadge>
    default:
      return <ToneBadge tone="neutral">Not computed</ToneBadge>
  }
}

function FeeTableRow({
  row,
  termId,
  canOverride,
  onChanged,
}: {
  row: FeeRow
  termId: number
  canOverride: boolean
  onChanged: (message: string) => void
}) {
  const [overriding, setOverriding] = useState(false)
  const [reason, setReason] = useState('')

  const pay = useMutation({
    mutationFn: () =>
      apiFetch<{ paid: string }>('/fees/demo-payment/', {
        method: 'POST',
        body: { enrolment: row.enrolment_id, term: termId },
      }),
    onSuccess: (r) => onChanged(`Demo payment of ${formatRupees(r.paid)} recorded for ${row.student}.`),
  })
  const override = useMutation({
    mutationFn: () =>
      apiFetch(`/fees/eligibility/${row.eligibility_id}/override/`, {
        method: 'POST',
        body: { reason },
      }),
    onSuccess: () => {
      setOverriding(false)
      onChanged(`${row.student} may now sit the exams. The override is recorded in the audit log.`)
    },
  })

  const owes = Number(row.outstanding) > 0
  const overridable = canOverride && !row.overridden && row.eligibility_id && row.decision !== 'eligible'

  return (
    <>
      <TableRow>
        <TableCell className="pl-4">
          <div className="font-medium">{row.student}</div>
          <div className="font-mono text-xs text-muted-foreground">{row.admission_number}</div>
        </TableCell>
        <TableCell>
          {row.section} · {row.roll_number}
        </TableCell>
        <TableCell className="text-right tabular-nums">{formatRupees(row.due)}</TableCell>
        <TableCell className="text-right tabular-nums">{formatRupees(row.paid)}</TableCell>
        <TableCell className={`text-right font-medium tabular-nums ${owes ? 'text-red-600' : ''}`}>
          {formatRupees(row.outstanding)}
        </TableCell>
        <TableCell>
          {decisionBadge(row)}
          {row.overridden && (
            <div className="mt-1 max-w-56 truncate text-xs text-muted-foreground" title={row.override_reason}>
              {row.override_reason}
            </div>
          )}
        </TableCell>
        <TableCell className="pr-4 text-right">
          <div className="flex justify-end gap-1.5">
            {owes && (
              <Button size="sm" variant="outline" onClick={() => pay.mutate()} disabled={pay.isPending}>
                <Wallet aria-hidden /> Demo pay
              </Button>
            )}
            {overridable && (
              <Button size="sm" variant="outline" onClick={() => setOverriding((v) => !v)}>
                <ShieldCheck aria-hidden /> Override
              </Button>
            )}
          </div>
        </TableCell>
      </TableRow>
      {(overriding || pay.error) && (
        <TableRow className="bg-muted/40 hover:bg-muted/40">
          <TableCell colSpan={7} className="px-4 py-3">
            <ErrorAlert error={pay.error ?? override.error} />
            {overriding && (
              <form
                className="grid gap-2 md:grid-cols-[1fr_auto] md:items-end"
                onSubmit={(e) => {
                  e.preventDefault()
                  override.mutate()
                }}
              >
                <label className="grid gap-1 text-sm">
                  Reason for allowing {row.student} to sit the exams (recorded permanently)
                  <Textarea value={reason} onChange={(e) => setReason(e.target.value)} minLength={10} required />
                </label>
                <Button type="submit" disabled={override.isPending || reason.trim().length < 10}>
                  Confirm override
                </Button>
              </form>
            )}
          </TableCell>
        </TableRow>
      )}
    </>
  )
}
