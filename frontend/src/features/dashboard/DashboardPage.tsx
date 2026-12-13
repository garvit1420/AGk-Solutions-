import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import {
  AlertCircle,
  ArrowRight,
  Award,
  CheckCircle2,
  CircleDashed,
  FileSpreadsheet,
  IndianRupee,
  ShieldAlert,
  TriangleAlert,
  Users,
} from 'lucide-react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'

import { BarList, ColumnChart, Meter, SegmentBar } from '@/components/charts'
import { ErrorAlert, SeverityBadge } from '@/components/common'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useCurrentUser } from '@/features/auth/currentUser'
import { BuildToday, STUDIO_ROLES } from '@/features/documents/home/BuildToday'
import { PaymentFeed } from '@/features/fees/PaymentFeed'
import { useStudentClasses } from '@/features/school/queries'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import { formatDateTime, formatRupees } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { DashboardData, TeachingOverview } from '@/types/api'

// Reserved status colours: always shown with an icon and a text label.
const STATUS = {
  good: 'var(--status-good)',
  warning: 'var(--status-warn)',
  critical: 'var(--status-bad)',
  neutral: 'var(--status-neutral)',
}

// Same roles the server allows to read fee payments.
const FEE_ROLES = new Set(['principal', 'admin', 'accountant'])

function greeting() {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

export function DashboardPage() {
  const user = useCurrentUser()
  const { termId } = useTerm()
  const dashboard = useQuery({
    queryKey: ['dashboard', termId],
    queryFn: ({ signal }) => apiFetch<DashboardData>('/dashboard/', { signal, query: { term: termId } }),
  })
  const d = dashboard.data
  // Fee money is for the office; a class teacher does not see it.
  const showFees = user.features.fees && FEE_ROLES.has(user.role)
  const firstName = user.full_name.split(' ')[0] || user.username

  const studio = STUDIO_ROLES.has(user.role)
  const termLine = d ? `${d.term.name} · Session ${d.term.academic_year} · ${user.school?.name}` : 'Loading…'

  return (
    <div className="grid gap-6">
      {studio ? (
        <>
          <BuildToday />
          <div className="mt-2">
            <h2 className="text-lg font-semibold tracking-tight">College at a glance</h2>
            <p className="text-sm text-muted-foreground">{termLine}</p>
          </div>
        </>
      ) : (
        <div>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            {greeting()}, {firstName}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">{termLine}</p>
        </div>
      )}
      <ErrorAlert error={dashboard.error} fallback="Could not load the dashboard." />

      {!d ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className={cn('h-32 rounded-xl', i > 3 && 'h-64 sm:col-span-2')} />
          ))}
        </div>
      ) : (
        <>
          {(user.role === 'class_teacher' || user.role === 'subject_teacher') && <MyClassesCard />}
          <div className={cn('grid gap-4 sm:grid-cols-2', showFees ? 'xl:grid-cols-4' : 'xl:grid-cols-3')}>
            <Kpi
              icon={Users}
              label="Students"
              value={d.students.toLocaleString('en-IN')}
              sub={`${d.sections} ${d.sections === 1 ? 'section' : 'sections'}`}
              to="/students"
            />
            {showFees && d.fees && (
            <Kpi
              icon={IndianRupee}
              label="Fees collected"
              value={`${d.fees.percent_collected}%`}
              sub={`${formatRupees(d.fees.collected)} of ${formatRupees(d.fees.due)}`}
              to="/fees"
            >
              <Meter value={Number(d.fees.percent_collected)} label="Fees collected" />
            </Kpi>
            )}
            <Kpi
              icon={FileSpreadsheet}
              label="Papers uploaded"
              value={`${d.exams.uploaded}/${d.exams.total}`}
              sub={d.exams.uploaded === d.exams.total ? 'All marks are in' : `${d.exams.total - d.exams.uploaded} still pending`}
              to="/exams"
            >
              <Meter value={d.exams.total ? (d.exams.uploaded / d.exams.total) * 100 : 0} label="Papers uploaded" />
            </Kpi>
            <Kpi
              icon={ShieldAlert}
              label="Open blockers"
              value={d.validation.last_run ? String(d.validation.open_blockers) : '—'}
              sub={
                !d.validation.last_run
                  ? 'Check not run yet'
                  : d.validation.open_blockers
                    ? `${d.validation.open_warnings} warnings also open`
                    : 'Ready to publish'
              }
              to="/validation"
              tone={d.validation.open_blockers ? 'bad' : d.validation.last_run ? 'good' : undefined}
            />
          </div>

          <Pipeline d={d} />

          {showFees && <PaymentFeed />}

          <div className="grid gap-4 lg:grid-cols-5">
            <Card className="lg:col-span-3">
              <CardHeader>
                <CardTitle>Grade distribution</CardTitle>
                <CardDescription>
                  {d.term.name} results, students with a complete result
                </CardDescription>
              </CardHeader>
              <CardContent>
                <ColumnChart
                  ariaLabel="Number of students by grade"
                  data={d.charts.grades.map((g) => ({ label: g.grade, value: g.count }))}
                  format={(v) => `${v.toLocaleString('en-IN')} students`}
                />
              </CardContent>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle>Open discrepancies by rule</CardTitle>
                <CardDescription>What still needs fixing before results can be published</CardDescription>
              </CardHeader>
              <CardContent>
                <BarList
                  ariaLabel="Open discrepancies by rule"
                  empty={d.validation.last_run ? 'No open discrepancies.' : 'Run the discrepancy check to see findings.'}
                  data={d.charts.findings_by_rule.slice(0, 6).map((r) => ({
                    label: r.title,
                    value: r.count,
                    badge: <SeverityBadge severity={r.severity} />,
                  }))}
                />
                {d.charts.findings_by_rule.length > 6 && (
                  <Link to="/validation" className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
                    All {d.charts.findings_by_rule.length} rules <ArrowRight className="size-3.5" aria-hidden />
                  </Link>
                )}
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-5">
            <Card className="lg:col-span-3">
              <CardHeader>
                <CardTitle>Average result by {user.term_label.toLowerCase()}</CardTitle>
                <CardDescription>Mean percentage, {d.term.name}</CardDescription>
              </CardHeader>
              <CardContent>
                <ColumnChart
                  ariaLabel={`Average percentage by ${user.term_label.toLowerCase()}`}
                  height={160}
                  data={d.charts.class_averages.map((c) => ({ label: `${user.term_label} ${c.class_number}`, value: Number(c.average) }))}
                  format={(v) => `${v.toFixed(1)}% average`}
                  scaleMax={100}
                  ticks={[
                    { value: 50, label: '50%' },
                    { value: 100, label: '100%' },
                  ]}
                />
              </CardContent>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle>Promotion</CardTitle>
                <CardDescription>From the annual result, all terms combined</CardDescription>
              </CardHeader>
              <CardContent>
                <SegmentBar
                  ariaLabel="Students by promotion decision"
                  segments={[
                    { key: 'promoted', label: 'Promoted', value: d.charts.promotion.promoted ?? 0, color: STATUS.good, icon: CheckCircle2 },
                    { key: 'compartment', label: 'Compartment', value: d.charts.promotion.compartment ?? 0, color: STATUS.warning, icon: TriangleAlert },
                    { key: 'detained', label: 'Detained', value: d.charts.promotion.detained ?? 0, color: STATUS.critical, icon: AlertCircle },
                    { key: 'incomplete', label: 'Incomplete', value: d.charts.promotion.incomplete ?? 0, color: STATUS.neutral, icon: CircleDashed },
                  ]}
                />
                <Link
                  to="/results/annual"
                  className="mt-4 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
                >
                  Annual results <ArrowRight className="size-3.5" aria-hidden />
                </Link>
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}

function Kpi({
  icon: Icon,
  label,
  value,
  sub,
  to,
  tone,
  children,
}: {
  icon: LucideIcon
  label: string
  value: string
  sub: string
  to: string
  tone?: 'good' | 'bad'
  children?: ReactNode
}) {
  return (
    <Link to={to} className="group rounded-xl outline-none focus-visible:ring-3 focus-visible:ring-ring/50">
      <Card className="h-full gap-3 transition-shadow group-hover:shadow-md">
        <CardContent className="grid gap-3">
          <div className="flex items-center justify-between">
            <span className="text-sm text-muted-foreground">{label}</span>
            <span className="flex size-8 items-center justify-center rounded-lg bg-accent text-accent-foreground">
              <Icon className="size-4" aria-hidden />
            </span>
          </div>
          <div
            className={cn(
              'text-3xl font-semibold tracking-tight tabular-nums',
              tone === 'bad' && 'text-red-600',
              tone === 'good' && 'text-emerald-600',
            )}
          >
            {value}
          </div>
          {children}
          <div className="text-xs text-muted-foreground">{sub}</div>
        </CardContent>
      </Card>
    </Link>
  )
}

type StepState = 'done' | 'active' | 'todo'

function Pipeline({ d }: { d: DashboardData }) {
  const user = useCurrentUser()
  const feesDone = (d.eligibility?.computed ?? 0) > 0
  const uploadDone = d.exams.total > 0 && d.exams.uploaded === d.exams.total
  const checkDone = Boolean(d.validation.last_run) && d.validation.open_blockers === 0
  const published = d.results.published > 0

  const allSteps: { label: string; detail: string; to: string; icon: LucideIcon; done: boolean }[] = [
    {
      label: 'Fees & eligibility',
      detail: feesDone && d.eligibility ? `${d.eligibility.blocked} blocked · ${d.eligibility.overridden} overridden` : 'Not computed',
      to: '/fees',
      icon: IndianRupee,
      done: feesDone,
    },
    {
      label: 'Marks uploaded',
      detail: `${d.exams.uploaded} of ${d.exams.total} papers`,
      to: '/exams',
      icon: FileSpreadsheet,
      done: uploadDone,
    },
    {
      label: 'Discrepancy check',
      detail: d.validation.last_run
        ? `${d.validation.open_blockers} blockers · last run ${formatDateTime(d.validation.last_run)}`
        : 'Not run yet',
      to: '/validation',
      icon: ShieldAlert,
      done: checkDone,
    },
    {
      label: 'Results published',
      detail: published
        ? `${d.results.published} published`
        : d.results.draft
          ? `${d.results.draft} drafts ready`
          : 'Not computed',
      to: '/results',
      icon: Award,
      done: published,
    },
  ]
  // The fee step is for the office; teachers see the marks-to-results steps only.
  const steps = allSteps.filter(
    (step) => step.to !== '/fees' || (user.features.fees && FEE_ROLES.has(user.role)),
  )
  const firstOpen = steps.findIndex((s) => !s.done)

  return (
    <Card>
      <CardHeader>
        <CardTitle>Result pipeline</CardTitle>
        <CardDescription>Each stage is verified against the one before it</CardDescription>
      </CardHeader>
      <CardContent>
        <ol className={cn('grid gap-3', steps.length === 4 ? 'md:grid-cols-4' : 'md:grid-cols-3')}>
          {steps.map((step, i) => {
            const state: StepState = step.done ? 'done' : i === firstOpen ? 'active' : 'todo'
            const Icon = step.icon
            return (
              <li key={step.label} className="relative list-none">
                <Link
                  to={step.to}
                  className={cn(
                    'flex h-full items-start gap-3 rounded-lg border p-3 transition-colors hover:bg-muted/60',
                    state === 'active' && 'border-primary/50 bg-accent/60',
                  )}
                >
                  <span
                    className={cn(
                      'flex size-9 shrink-0 items-center justify-center rounded-full',
                      state === 'done' && 'bg-emerald-100 text-emerald-700',
                      state === 'active' && 'bg-primary text-primary-foreground',
                      state === 'todo' && 'bg-muted text-muted-foreground',
                    )}
                  >
                    {state === 'done' ? <CheckCircle2 className="size-4" aria-hidden /> : <Icon className="size-4" aria-hidden />}
                  </span>
                  <span className="min-w-0">
                    <span className="flex items-center gap-1.5 text-sm font-medium">
                      <span className="text-muted-foreground">{i + 1}.</span> {step.label}
                    </span>
                    <span className="mt-0.5 block text-xs text-muted-foreground">{step.detail}</span>
                    <span className="sr-only">
                      {state === 'done' ? 'Complete' : state === 'active' ? 'Next step' : 'Not started'}
                    </span>
                  </span>
                </Link>
              </li>
            )
          })}
        </ol>
      </CardContent>
    </Card>
  )
}

/** A teacher's own classes: the one they run, and where they teach which subject. */
function MyClassesCard() {
  const classes = useStudentClasses()
  const teaching = useQuery({
    queryKey: ['teaching'],
    queryFn: ({ signal }) => apiFetch<TeachingOverview>('/teaching/', { signal }),
  })
  if (!classes.data) return <Skeleton className="h-56 rounded-xl" />

  const subjectsBySection = new Map(
    (teaching.data?.sections ?? []).map((section) => [
      section.id,
      section.subjects.filter((subject) => subject.mine).map((subject) => subject.name),
    ]),
  )
  const own = classes.data.filter((c) => c.mine)
  const taught = classes.data.filter((c) => !c.mine && (subjectsBySection.get(c.id) ?? []).length > 0)
  const students = [...own, ...taught].reduce((sum, c) => sum + c.students, 0)

  return (
    <Card>
      <CardHeader>
        <CardTitle>My sections</CardTitle>
        <CardDescription>The sections you coordinate and the ones you teach in.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5">
        <div className="grid gap-3 sm:grid-cols-3">
          <Figure value={students.toLocaleString('en-IN')} label="Total students" />
          <Figure value={String(own.length + taught.length)} label="Sections in all" />
          <Figure value={String(taught.length)} label="Sections I teach in" />
        </div>
      </CardContent>
    </Card>
  )
}

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <div className="rounded-lg bg-muted/50 px-4 py-3">
      <div className="text-2xl font-semibold tracking-tight">{value}</div>
      <div className="text-sm text-muted-foreground">{label}</div>
    </div>
  )
}
