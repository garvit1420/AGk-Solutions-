import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Calculator, FileText, Send } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'

import { ErrorAlert, PageHeader, Select, SuccessAlert, ToneBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useSections } from '@/features/school/queries'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import type { AnnualList, AnnualRow, Promotion } from '@/types/api'

import { ResultsTabs } from './ResultsTabs'

const PROMOTION_TONE: Record<Promotion, 'good' | 'warn' | 'bad' | 'neutral'> = {
  promoted: 'good',
  compartment: 'warn',
  detained: 'bad',
  incomplete: 'neutral',
}
const PROMOTION_SHORT: Record<Promotion, string> = {
  promoted: 'Promoted',
  compartment: 'Compartment',
  detained: 'Detained',
  incomplete: 'Incomplete',
}

function promotionBadge(r: AnnualRow) {
  if (r.status === 'withheld') return <ToneBadge tone="warn">Withheld</ToneBadge>
  return <ToneBadge tone={PROMOTION_TONE[r.promotion]}>{PROMOTION_SHORT[r.promotion]}</ToneBadge>
}

function describeRules({ terms, rules }: AnnualList, period: string) {
  const weights = terms.map((t) => `${t.name} × ${Number(t.weight_percent)}%`).join(' + ')
  const pass = `Pass mark ${Number(rules.passing_percent)}% per subject.`
  const max = rules.compartment_max_subjects
  const senior =
    max > 0
      ? `failing up to ${max} subject${max === 1 ? '' : 's'} means a supplementary exam; more means the year is repeated.`
      : 'failing any subject means the year is repeated.'
  const rte =
    rules.no_detention_up_to_class > 0
      ? `Up to ${period} ${rules.no_detention_up_to_class} everyone is promoted; above that, ${senior}`
      : `In every ${period}, ${senior}`
  return `Each subject: ${weights}. ${pass} ${rte}`
}

export function AnnualResultsPage() {
  const user = useCurrentUser()
  const { termId } = useTerm()
  const queryClient = useQueryClient()
  const sections = useSections()
  const [params, setParams] = useSearchParams()
  const section = params.get('section') ?? ''
  const promotion = params.get('promotion') ?? ''
  const [notice, setNotice] = useState<string | null>(null)

  function setFilter(key: 'section' | 'promotion', value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  const annual = useQuery({
    queryKey: ['annual', termId, section, promotion],
    queryFn: ({ signal }) =>
      apiFetch<AnnualList>('/results/annual/', { signal, query: { term: termId, section, promotion } }),
  })
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['annual'] })
    void queryClient.invalidateQueries({ queryKey: ['results'] })
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
  }
  const compute = useMutation({
    mutationFn: () =>
      apiFetch<{ computed: number }>('/results/annual/compute/', { method: 'POST', body: { term: termId } }),
    onSuccess: (r) => {
      setNotice(`Computed annual results for ${r.computed} students (term results were refreshed first).`)
      refresh()
    },
  })
  const publish = useMutation({
    mutationFn: () =>
      apiFetch<{ published: number }>('/results/annual/publish/', { method: 'POST', body: { term: termId } }),
    onSuccess: (r) => {
      setNotice(`Published ${r.published} annual results.`)
      refresh()
    },
  })

  const counts = annual.data?.counts
  const canCompute = user.role === 'admin' || user.role === 'principal'
  const canPublish = user.role === 'principal'

  return (
    <div className="grid gap-4">
      <ResultsTabs />
      <PageHeader
        title="Annual result & promotion"
        description={annual.data ? describeRules(annual.data, user.term_label.toLowerCase()) : 'Loading…'}
        actions={
          <>
            {canCompute && (
              <Button variant="outline" onClick={() => compute.mutate()} disabled={compute.isPending}>
                <Calculator aria-hidden /> {compute.isPending ? 'Computing…' : 'Compute annual result'}
              </Button>
            )}
            {canPublish && (
              <Button
                onClick={() => {
                  if (window.confirm('Publish all draft annual results?')) publish.mutate()
                }}
                disabled={publish.isPending}
              >
                <Send aria-hidden /> Publish
              </Button>
            )}
          </>
        }
      />
      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={compute.error ?? publish.error} />

      {counts && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {(['promoted', 'compartment', 'detained', 'incomplete'] as Promotion[]).map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => setFilter('promotion', promotion === p ? '' : p)}
              className={`rounded-xl border bg-card px-4 py-3 text-left transition-colors hover:bg-muted ${promotion === p ? 'ring-2 ring-ring' : ''}`}
            >
              <div className="text-xs text-muted-foreground">{PROMOTION_SHORT[p]}</div>
              <div className="text-2xl font-semibold tabular-nums">{counts.promotion[p] ?? 0}</div>
            </button>
          ))}
          {user.features.fees && (
            <div className="rounded-xl border bg-card px-4 py-3">
              <div className="text-xs text-muted-foreground">Withheld (fees)</div>
              <div className="text-2xl font-semibold tabular-nums">{counts.status.withheld ?? 0}</div>
            </div>
          )}
        </div>
      )}

      <Card className="py-4">
        <CardContent className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">
            Section
            <Select value={section} onChange={(e) => setFilter('section', e.target.value)}>
              <option value="">All sections</option>
              {sections.data?.results.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.class_name} - {s.name}
                </option>
              ))}
            </Select>
          </label>
          {promotion && (
            <Button variant="ghost" size="sm" onClick={() => setFilter('promotion', '')}>
              Show everyone
            </Button>
          )}
          <span className="ml-auto pb-1.5 text-sm text-muted-foreground">
            {annual.data?.results.length ?? 0} students
          </span>
        </CardContent>
      </Card>

      <ErrorAlert error={annual.error} fallback="Could not load annual results." />
      <Card className="py-0">
        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Student</TableHead>
                <TableHead>Section</TableHead>
                <TableHead className="text-right">Annual %</TableHead>
                <TableHead>Grade</TableHead>
                <TableHead>Promotion</TableHead>
                <TableHead className="hidden lg:table-cell">Note</TableHead>
                <TableHead className="pr-4 text-right">Grade card</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {annual.isPending &&
                Array.from({ length: 8 }, (_, i) => (
                  <TableRow key={i}>
                    <TableCell colSpan={7} className="px-4">
                      <Skeleton className="h-5" />
                    </TableCell>
                  </TableRow>
                ))}
              {annual.data?.results.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                    {promotion || section
                      ? 'No students match these filters.'
                      : 'No annual results yet. Press "Compute annual result".'}
                  </TableCell>
                </TableRow>
              )}
              {annual.data?.results.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="pl-4">
                    <div className="font-medium">{r.student}</div>
                    <div className="font-mono text-xs text-muted-foreground">{r.admission_number}</div>
                  </TableCell>
                  <TableCell>
                    {r.section} · {r.roll_number}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{r.percent}</TableCell>
                  <TableCell className="font-medium">{r.grade}</TableCell>
                  <TableCell>
                    {promotionBadge(r)}
                    {r.status === 'draft' && <span className="ml-1 text-xs text-muted-foreground">draft</span>}
                  </TableCell>
                  <TableCell className="hidden max-w-80 truncate text-xs text-muted-foreground lg:table-cell" title={r.status === 'withheld' ? r.withheld_reason : r.promotion_note}>
                    {r.status === 'withheld' ? r.withheld_reason : r.promotion_note}
                  </TableCell>
                  <TableCell className="pr-4 text-right">
                    <Link
                      to={`/print/annual-card/${r.id}`}
                      className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
                    >
                      <FileText className="size-3.5" aria-hidden /> View
                    </Link>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
