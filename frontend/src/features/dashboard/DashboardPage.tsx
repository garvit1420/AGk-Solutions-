import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import { ArrowRight, FileCheck2, FileSpreadsheet, IndianRupee, ShieldAlert, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'

import { ErrorAlert, PageHeader, ToneBadge } from '@/components/common'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import { formatDateTime, formatRupees } from '@/lib/format'
import type { DashboardData } from '@/types/api'

export function DashboardPage() {
  const user = useCurrentUser()
  const { termId } = useTerm()
  const dashboard = useQuery({
    queryKey: ['dashboard', termId],
    queryFn: ({ signal }) => apiFetch<DashboardData>('/dashboard/', { signal, query: { term: termId } }),
  })
  const d = dashboard.data

  return (
    <div className="grid gap-6">
      <PageHeader
        title={`Welcome${user.full_name ? `, ${user.full_name}` : ''}`}
        description={
          d
            ? `${d.term.name} · ${d.term.academic_year} · ${d.students.toLocaleString('en-IN')} students in ${d.sections} sections`
            : 'Loading…'
        }
      />
      <ErrorAlert error={dashboard.error} fallback="Could not load the dashboard." />

      {!d ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} className="h-44" />
          ))}
        </div>
      ) : (
        <ol className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <Stage
            step={1}
            icon={IndianRupee}
            title="Fees & eligibility"
            to="/fees"
            status={
              d.eligibility.computed === 0 ? (
                <ToneBadge tone="warn">Not computed</ToneBadge>
              ) : d.eligibility.blocked ? (
                <ToneBadge tone="warn">{d.eligibility.blocked} blocked</ToneBadge>
              ) : (
                <ToneBadge tone="good">Done</ToneBadge>
              )
            }
            lines={[
              ['Collected', `${formatRupees(d.fees.collected)} of ${formatRupees(d.fees.due)} (${d.fees.percent_collected}%)`],
              ['Eligible', d.eligibility.eligible],
              ['Blocked (Class 9+)', d.eligibility.blocked],
              ['Report card withheld', d.eligibility.withheld],
              ['Principal overrides', d.eligibility.overridden],
            ]}
          />
          <Stage
            step={2}
            icon={FileSpreadsheet}
            title="Attendance & marks upload"
            to="/exams"
            status={
              d.exams.uploaded === d.exams.total ? (
                <ToneBadge tone="good">All uploaded</ToneBadge>
              ) : (
                <ToneBadge tone="warn">{d.exams.total - d.exams.uploaded} pending</ToneBadge>
              )
            }
            lines={[
              ['Exam papers', d.exams.total],
              ['Uploaded', d.exams.uploaded],
              ['Not yet uploaded', d.exams.total - d.exams.uploaded],
            ]}
          />
          <Stage
            step={3}
            icon={ShieldAlert}
            title="Discrepancy check"
            to="/validation"
            status={
              !d.validation.last_run ? (
                <ToneBadge tone="warn">Not run</ToneBadge>
              ) : d.validation.open_blockers ? (
                <ToneBadge tone="bad">{d.validation.open_blockers} blockers</ToneBadge>
              ) : (
                <ToneBadge tone="good">No blockers</ToneBadge>
              )
            }
            lines={[
              ['Last run', formatDateTime(d.validation.last_run)],
              ['Open blockers', d.validation.open_blockers],
              ['Open warnings', d.validation.open_warnings],
              ['Resolved / closed', d.validation.closed],
            ]}
          />
          <Stage
            step={4}
            icon={ShieldCheck}
            title="Results"
            to="/results"
            status={
              d.results.published ? (
                <ToneBadge tone="good">Published</ToneBadge>
              ) : d.results.draft ? (
                <ToneBadge tone="info">Draft</ToneBadge>
              ) : (
                <ToneBadge tone="neutral">Not computed</ToneBadge>
              )
            }
            lines={[
              ['Draft', d.results.draft],
              ['Published', d.results.published],
              ['Withheld (fees)', d.results.withheld],
            ]}
          />
          <Stage
            step={5}
            icon={FileCheck2}
            title="Report cards & PTM"
            to="/results"
            status={
              d.results.published ? (
                <ToneBadge tone="good">Ready to print</ToneBadge>
              ) : (
                <ToneBadge tone="neutral">After publishing</ToneBadge>
              )
            }
            lines={[
              ['Report cards', d.results.published],
              ['PTM sheets', `${d.sections} sections`],
            ]}
          />
        </ol>
      )}
    </div>
  )
}

interface StageProps {
  step: number
  icon: LucideIcon
  title: string
  to: string
  status: ReactNode
  lines: [string, ReactNode][]
}

function Stage({ step, icon: Icon, title, to, status, lines }: StageProps) {
  return (
    <li className="list-none">
      <Card className="h-full">
        <CardHeader className="flex flex-row items-start justify-between gap-2">
          <div className="flex items-center gap-3">
            <div className="flex size-9 items-center justify-center rounded-lg bg-muted">
              <Icon className="size-4" aria-hidden />
            </div>
            <div>
              <div className="text-xs text-muted-foreground">Step {step}</div>
              <CardTitle className="text-base">{title}</CardTitle>
            </div>
          </div>
          {status}
        </CardHeader>
        <CardContent className="grid gap-3">
          <dl className="grid gap-1.5 text-sm">
            {lines.map(([label, value]) => (
              <div key={label} className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="text-right font-medium tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <Link
            to={to}
            className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
          >
            Open <ArrowRight className="size-3.5" aria-hidden />
          </Link>
        </CardContent>
      </Card>
    </li>
  )
}
