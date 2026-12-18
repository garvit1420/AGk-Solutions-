import { type ReactNode, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, FlaskConical, Loader2, Play, UserRoundX } from 'lucide-react'
import { Link } from 'react-router'

import {
  ErrorAlert,
  PageHeader,
  Select,
  SeverityBadge,
  SuccessAlert,
  Textarea,
  ToneBadge,
} from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useSections } from '@/features/school/queries'
import { useTerm } from '@/features/term/termContext'
import { TeacherBlockers } from '@/features/validation/TeacherBlockers'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type {
  DemoCheck,
  DiscrepancyRow,
  Paginated,
  PendingTeacher,
  ValidationRunInfo,
  ValidationSummary,
} from '@/types/api'

const PAGE_SIZE = 50

export function ValidationPage() {
  const user = useCurrentUser()
  const { termId, term } = useTerm()
  const queryClient = useQueryClient()
  const canResolve = user.role === 'principal'
  const [notice, setNotice] = useState<string | null>(null)
  const [filters, setFilters] = useState({
    status: 'open',
    severity: '',
    rule: '',
    section: '',
    mine: false,
  })
  const [page, setPage] = useState(1)
  const [semester, setSemester] = useState('')
  const [branch, setBranch] = useState('')
  const sections = useSections()
  const semesters = [...new Set((sections.data?.results ?? []).map((s) => s.class_number))].sort((a, b) => a - b)

  const summary = useQuery({
    queryKey: ['validation-summary', termId, semester, branch],
    queryFn: ({ signal }) =>
      apiFetch<ValidationSummary>('/validation/summary/', { signal, query: { term: termId, semester, department: branch } }),
    placeholderData: keepPreviousData,
  })
  const demo = useQuery({
    queryKey: ['validation-demo', termId],
    queryFn: ({ signal }) => apiFetch<DemoCheck>('/validation/demo-check/', { signal, query: { term: termId } }),
  })
  const pending = useQuery({
    queryKey: ['pending-teachers', termId, semester, branch],
    queryFn: ({ signal }) =>
      apiFetch<{ results: PendingTeacher[] }>('/exams/pending-teachers/', {
        signal,
        query: { term: termId, semester, department: branch },
      }),
  })
  const pendingTeachers = pending.data?.results ?? []
  const findings = useQuery({
    queryKey: ['discrepancies', termId, semester, branch, filters, page],
    queryFn: ({ signal }) =>
      apiFetch<Paginated<DiscrepancyRow>>('/discrepancies/', {
        signal,
        query: { term: termId, semester, department: branch, ...filters, mine: filters.mine ? '1' : '', page },
      }),
    placeholderData: keepPreviousData,
  })

  const refreshAll = () => {
    for (const key of ['fix-requests', 'validation-summary', 'validation-demo', 'discrepancies', 'pending-teachers', 'dashboard']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }

  const run = useMutation({
    mutationFn: () => apiFetch<ValidationRunInfo>('/validation/run/', { method: 'POST', body: { term: termId } }),
    onSuccess: (r) => {
      setNotice(
        `Checked ${r.records_checked.toLocaleString('en-IN')} records with ${r.rules_executed} rules: ` +
          `${r.blocker_count} blockers, ${r.warning_count} warnings, ${r.info_count} info.`,
      )
      setPage(1)
      refreshAll()
    },
  })

  function setFilter<K extends keyof typeof filters>(key: K, value: (typeof filters)[K]) {
    setFilters((f) => ({ ...f, [key]: value }))
    setPage(1)
  }

  const s = summary.data
  const pageCount = Math.max(1, Math.ceil((findings.data?.count ?? 0) / PAGE_SIZE))

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Discrepancy check (TR)"
        description={`${term.name}: marks are checked for gaps and errors. Results can be published only when no blocker is open.`}
        actions={
          canResolve && (
            <Button onClick={() => run.mutate()} disabled={run.isPending}>
              {run.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Play aria-hidden />}
              Run discrepancy check
            </Button>
          )
        }
      />
      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={run.error} />

      {demo.data?.available && <DemoBanner demo={demo.data} />}

      <div className="flex flex-wrap items-end gap-3">
        <FilterSelect
          label="Semester"
          value={semester}
          onChange={(v) => {
            setSemester(v)
            setFilter('section', '')
          }}
        >
          <option value="">All semesters</option>
          {semesters.map((n) => (
            <option key={n} value={n}>
              {user.term_label} {n}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect
          label="Branch"
          value={branch}
          onChange={(v) => {
            setBranch(v)
            setFilter('section', '')
          }}
        >
          <option value="">All branches</option>
          {s?.branches.map((b) => (
            <option key={b.id} value={b.id}>
              {b.code}
            </option>
          ))}
        </FilterSelect>
        {(semester || branch) && (
          <p className="pb-2 text-sm text-muted-foreground">
            Numbers and lists below are for{' '}
            {[semester && `${user.term_label} ${semester}`, s?.branches.find((b) => String(b.id) === branch)?.code]
              .filter(Boolean)
              .join(' · ')}{' '}
            only.
          </p>
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Open blockers" value={s?.open.blocker} tone="text-red-600" hint="Must be fixed before publishing" />
        <Stat label="Open warnings" value={s?.open.warning} tone="text-amber-600" hint="Need a human decision" />
        <Stat label="Info" value={s?.open.info} tone="text-sky-600" hint="For awareness" />
        <Card className="gap-1 py-3">
          <CardContent className="px-4">
            <div className="text-xs text-muted-foreground">Status</div>
            {!s ? (
              <Skeleton className="mt-1 h-6 w-24" />
            ) : !s.last_run ? (
              <div className="text-sm">Not run yet</div>
            ) : s.ready_to_publish ? (
              <ToneBadge tone="good">Ready to publish</ToneBadge>
            ) : (
              <ToneBadge tone="bad">Not ready</ToneBadge>
            )}
            {s?.last_run && (
              <div className="mt-1 text-xs text-muted-foreground">
                Last run {formatDateTime(s.last_run.started_at)}
                {s.last_run.triggered_by ? ` by ${s.last_run.triggered_by}` : ''}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {canResolve && <TeacherBlockers termId={termId} semester={semester} branch={branch} />}

      <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Findings by rule</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-1">
            {s?.by_rule.length === 0 && <p className="text-sm text-muted-foreground">No findings yet.</p>}
            {s?.by_rule.map((r) => (
              <button
                key={r.code}
                type="button"
                onClick={() => setFilter('rule', filters.rule === r.code ? '' : r.code)}
                className={`flex items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted ${filters.rule === r.code ? 'bg-muted' : ''}`}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <span className="font-mono text-xs text-muted-foreground">{r.code}</span>
                  <span className="truncate">{r.title}</span>
                </span>
                <span className="flex shrink-0 items-center gap-2">
                  <SeverityBadge severity={r.severity} />
                  <span className="w-14 text-right tabular-nums">
                    {r.open} <span className="text-xs text-muted-foreground">open</span>
                  </span>
                </span>
              </button>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <UserRoundX className="size-4" aria-hidden /> Teachers with pending uploads
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3">
            {pending.data && pendingTeachers.length === 0 && (
              <p className="text-sm text-muted-foreground">Every paper is fully uploaded.</p>
            )}
            {pendingTeachers.map((t) => (
              <div key={t.teacher_id ?? 0} className="rounded-lg border p-3">
                <div className="flex justify-between gap-2 text-sm">
                  <span className="font-medium">{t.teacher}</span>
                  <span className="text-muted-foreground tabular-nums">{t.phone}</span>
                </div>
                <ul className="mt-1 grid gap-0.5 text-sm">
                  {t.exams.map((e) => (
                    <li key={e.id} className="flex justify-between gap-2">
                      <Link to={`/exams/${e.id}`} className="truncate hover:underline">
                        {e.label}
                      </Link>
                      <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                        {e.marks_count}/{e.enrolled} marks
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      <Card className="py-4">
        <CardContent className="flex flex-wrap items-end gap-3">
          <FilterSelect label="Status" value={filters.status} onChange={(v) => setFilter('status', v)}>
            <option value="open">Open</option>
            <option value="">All</option>
            <option value="resolved">Resolved</option>
            <option value="acknowledged">Acknowledged</option>
            <option value="dismissed">Dismissed</option>
          </FilterSelect>
          <FilterSelect label="Severity" value={filters.severity} onChange={(v) => setFilter('severity', v)}>
            <option value="">All</option>
            <option value="blocker">Blockers</option>
            <option value="warning">Warnings</option>
            <option value="info">Info</option>
          </FilterSelect>
          <SectionFilter
            semester={semester}
            sectionIds={s?.branches.find((b) => String(b.id) === branch)?.section_ids}
            value={filters.section} onChange={(v) => setFilter('section', v)} />
          <label className="flex items-center gap-2 pb-1.5 text-sm">
            <input type="checkbox" checked={filters.mine} onChange={(e) => setFilter('mine', e.target.checked)} />
            Assigned to me
          </label>
          {filters.rule && (
            <Button variant="ghost" size="sm" onClick={() => setFilter('rule', '')}>
              Clear rule {filters.rule}
            </Button>
          )}
          <span className="ml-auto text-sm text-muted-foreground">{findings.data?.count ?? 0} findings</span>
        </CardContent>
      </Card>

      <ErrorAlert error={findings.error} fallback="Could not load findings." />
      <div className="grid gap-2">
        {findings.isPending && Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-20" />)}
        {findings.data?.results.length === 0 && (
          <Card>
            <CardContent className="py-8 text-center text-sm text-muted-foreground">
              {s?.last_run ? 'No findings match these filters.' : 'Run the discrepancy check to see findings.'}
            </CardContent>
          </Card>
        )}
        {findings.data?.results.map((d) => (
          <FindingCard
            key={`${d.id}:${d.status}`}
            finding={d}
            canResolve={canResolve}
            canDismissBlocker={user.role === 'principal'}
            onClosed={(message) => {
              setNotice(message)
              refreshAll()
            }}
          />
        ))}
      </div>
      {pageCount > 1 && (
        <div className="flex items-center justify-end gap-2 text-sm">
          <span className="text-muted-foreground">
            Page {page} of {pageCount}
          </span>
          <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            <ChevronLeft />
          </Button>
          <Button
            variant="outline"
            size="icon-sm"
            aria-label="Next page"
            disabled={page >= pageCount}
            onClick={() => setPage((p) => p + 1)}
          >
            <ChevronRight />
          </Button>
        </div>
      )}
    </div>
  )
}

function Stat({ label, value, tone, hint }: { label: string; value: number | undefined; tone: string; hint: string }) {
  return (
    <Card className="gap-1 py-3">
      <CardContent className="px-4">
        <div className="text-xs text-muted-foreground">{label}</div>
        {value === undefined ? (
          <Skeleton className="mt-1 h-7 w-12" />
        ) : (
          <div className={`text-2xl font-semibold tabular-nums ${value ? tone : ''}`}>{value}</div>
        )}
        <div className="text-xs text-muted-foreground">{hint}</div>
      </CardContent>
    </Card>
  )
}

function DemoBanner({ demo }: { demo: DemoCheck }) {
  const [open, setOpen] = useState(false)
  if (!demo.validated) {
    return (
      <Card className="border-dashed py-4">
        <CardContent className="flex items-center gap-2 text-sm">
          <FlaskConical className="size-4" aria-hidden /> Demo data: {demo.planted} errors were deliberately planted. Run
          the discrepancy check to see how many the engine finds.
        </CardContent>
      </Card>
    )
  }
  const perfect = demo.found === demo.planted && demo.extra === 0
  return (
    <Card className={`py-4 ${perfect ? 'border-emerald-300 dark:border-emerald-800' : 'border-amber-300'}`}>
      <CardContent className="grid gap-3">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
          <span className="flex items-center gap-2 text-sm font-medium">
            <FlaskConical className="size-4" aria-hidden /> Demo verification
          </span>
          <span className="text-sm">
            Planted <b className="tabular-nums">{demo.planted}</b>
          </span>
          <span className="text-sm">
            Found <b className="tabular-nums text-emerald-600">{demo.found}</b>
          </span>
          <span className="text-sm">
            Missed <b className="tabular-nums">{(demo.planted ?? 0) - (demo.found ?? 0)}</b>
          </span>
          <span className="text-sm">
            Not planted <b className="tabular-nums">{demo.extra}</b>
          </span>
          <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setOpen((v) => !v)}>
            {open ? 'Hide' : 'Show'} per-rule detail
          </Button>
        </div>
        {open && (
          <div className="grid gap-1 text-sm sm:grid-cols-2 lg:grid-cols-3">
            {demo.per_rule?.map((r) => (
              <div key={r.rule} className="flex justify-between gap-2 rounded-md bg-muted/50 px-2 py-1">
                <span className="truncate">
                  <span className="font-mono text-xs text-muted-foreground">{r.rule}</span> {r.title}
                </span>
                <span className="tabular-nums">
                  {r.found}/{r.planted}
                </span>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function FilterSelect({
  label,
  value,
  onChange,
  children,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  children: ReactNode
}) {
  return (
    <label className="grid gap-1 text-sm">
      {label}
      <Select value={value} onChange={(e) => onChange(e.target.value)}>
        {children}
      </Select>
    </label>
  )
}

function SectionFilter({
  semester,
  sectionIds,
  value,
  onChange,
}: {
  semester: string
  sectionIds?: number[]
  value: string
  onChange: (v: string) => void
}) {
  const sections = useSections()
  const options = (sections.data?.results ?? []).filter(
    (s) => (!semester || String(s.class_number) === semester) && (!sectionIds || sectionIds.includes(s.id)),
  )
  return (
    <FilterSelect label="Section" value={value} onChange={onChange}>
      <option value="">All sections</option>
      {options.map((s) => (
        <option key={s.id} value={s.id}>
          {s.class_name} - {s.name}
        </option>
      ))}
    </FilterSelect>
  )
}

type CloseAction = 'acknowledge' | 'dismiss' | 'resolve'

function FindingCard({
  finding: d,
  canResolve,
  canDismissBlocker,
  onClosed,
}: {
  finding: DiscrepancyRow
  canResolve: boolean
  canDismissBlocker: boolean
  onClosed: (message: string) => void
}) {
  const [action, setAction] = useState<CloseAction | null>(null)
  const [note, setNote] = useState('')
  const close = useMutation({
    mutationFn: () =>
      apiFetch(`/discrepancies/${d.id}/close/`, { method: 'POST', body: { action, note } }),
    onSuccess: () => onClosed(`${d.rule_code} closed: ${action}.`),
  })

  const isOpen = d.status === 'open'
  const actions: { key: CloseAction; label: string }[] = []
  if (isOpen && canResolve) {
    actions.push({ key: 'resolve', label: 'Mark fixed' })
    if (d.severity !== 'blocker') actions.push({ key: 'acknowledge', label: 'Acknowledge' })
    if (d.severity !== 'blocker' || canDismissBlocker) actions.push({ key: 'dismiss', label: 'Not an error' })
  }

  return (
    <Card className={`py-3 ${isOpen ? '' : 'opacity-75'}`}>
      <CardContent className="grid gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={d.severity} />
          <span className="font-mono text-xs text-muted-foreground">{d.rule_code}</span>
          <span className="text-sm font-medium">{d.rule_title}</span>
          {d.section && <span className="text-xs text-muted-foreground">· {d.section}</span>}
          {!isOpen && <ToneBadge tone="good">{d.status_label}</ToneBadge>}
          <span className="ml-auto text-xs text-muted-foreground">
            {d.responsible_teacher ? `Owner: ${d.responsible_teacher}` : ''}
          </span>
        </div>
        <p className="text-sm">{d.message}</p>
        {!isOpen && d.resolution_note && (
          <p className="text-xs text-muted-foreground">
            {d.resolved_by ? `${d.resolved_by}: ` : ''}
            {d.resolution_note} ({formatDateTime(d.resolved_at)})
          </p>
        )}
        {(d.exam_id || actions.length > 0) && (
          <div className="flex flex-wrap gap-2">
            {d.exam_id && (
              <Link to={`/exams/${d.exam_id}`} className="text-sm font-medium text-primary hover:underline">
                Open paper to fix →
              </Link>
            )}
            <span className="ml-auto flex gap-1.5">
              {actions.map((a) => (
                <Button
                  key={a.key}
                  size="sm"
                  variant={action === a.key ? 'default' : 'outline'}
                  onClick={() => setAction(action === a.key ? null : a.key)}
                >
                  {a.label}
                </Button>
              ))}
            </span>
          </div>
        )}
        {action && (
          <form
            className="grid gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              close.mutate()
            }}
          >
            <Textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={
                action === 'resolve'
                  ? 'What was corrected? Re-running the check will reopen this if it is not actually fixed.'
                  : 'Why is this acceptable? This note is kept permanently.'
              }
              minLength={5}
              required
            />
            <ErrorAlert error={close.error} />
            <div className="flex justify-end">
              <Button type="submit" size="sm" disabled={close.isPending || note.trim().length < 5}>
                Confirm
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  )
}
