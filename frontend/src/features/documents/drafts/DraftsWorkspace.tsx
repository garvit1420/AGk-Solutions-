import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Award,
  BadgeCheck,
  ChevronLeft,
  ChevronRight,
  CircleSlash,
  Download,
  FileStack,
  Info,
  Loader2,
  PenTool,
  Printer,
  RefreshCw,
  Search,
  ShieldQuestion,
  Sparkles,
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { cn } from '@/lib/utils'

import { approveDocument, approveRun, keys, useRun, useRunDocuments, useRuns } from '../api'
import { MM_TO_PX, DocumentPage } from '../render/DocumentPage'
import { allElements, sideView } from '../render/sides'
import { refLabel, sampleText, sourceById } from '../fields'
import type { DocBrief, DocFull, DocStatus, Project, RunDetail, Template } from '../types'

const STATUS: Record<DocStatus, { label: string; dot: string; chip: string; help: string }> = {
  ready: { label: 'Ready', dot: 'bg-emerald-500', chip: 'bg-emerald-50 text-emerald-800 ring-emerald-200', help: 'Every required field was filled from the sources.' },
  needs_review: { label: 'Needs review', dot: 'bg-amber-400', chip: 'bg-amber-50 text-amber-900 ring-amber-200', help: 'Complete, with something worth checking.' },
  incomplete: { label: 'Incomplete', dot: 'bg-orange-500', chip: 'bg-orange-50 text-orange-900 ring-orange-200', help: 'A required field has no value. It is left blank, never guessed.' },
  blocked: { label: 'Blocked', dot: 'bg-red-500', chip: 'bg-red-50 text-red-800 ring-red-200', help: 'Its identifier is blank or shared, or several records matched it, so information from other sources was not attached. It cannot be approved or printed.' },
}

type Filter = 'all' | DocStatus

export function DraftsWorkspace({
  project,
  runParam,
  onRun,
  onGenerate,
  onDesign,
  notify,
}: {
  project: Project
  runParam: string | null
  onRun: (id: number) => void
  onGenerate: () => void
  onDesign: () => void
  notify: (t: string) => void
}) {
  const runId = runParam ? Number(runParam) : (project.latest_run?.id ?? null)
  const run = useRun(runId)
  const runs = useRuns(project.id)

  if (runId === null) {
    return (
      <div className="mx-auto flex max-w-lg flex-col items-center px-6 py-20 text-center">
        <div className="mb-5 flex size-16 items-center justify-center rounded-3xl bg-gradient-to-br from-indigo-100 to-violet-100">
          <FileStack className="size-7 text-primary" />
        </div>
        <h2 className="text-xl font-semibold tracking-tight">No drafts yet</h2>
        <p className="mt-2 text-sm text-muted-foreground">
          When the design is connected to your information, generate the documents. Each one appears here to check, approve and print.
        </p>
        <div className="mt-6 flex gap-2">
          <Button variant="outline" onClick={onDesign}>
            <PenTool /> Design
          </Button>
          <Button onClick={onGenerate}>
            <Sparkles /> Generate
          </Button>
        </div>
      </div>
    )
  }
  if (run.isPending) {
    return (
      <div className="flex h-full items-center justify-center">
        <Loader2 className="size-6 animate-spin text-primary" />
      </div>
    )
  }
  if (run.isError) return <p className="p-10 text-center text-sm text-red-700">{run.error.message}</p>

  return (
    <RunView
      key={run.data.id}
      project={project}
      run={run.data}
      runs={runs.data ?? []}
      onRun={onRun}
      onGenerate={onGenerate}
      onDesign={onDesign}
      notify={notify}
    />
  )
}

function RunView({
  project,
  run,
  runs,
  onRun,
  onGenerate,
  onDesign,
  notify,
}: {
  project: Project
  run: RunDetail
  runs: { id: number; number: number; created_at: string; summary: RunDetail['summary'] }[]
  onRun: (id: number) => void
  onGenerate: () => void
  onDesign: () => void
  notify: (t: string) => void
}) {
  const client = useQueryClient()
  const [filter, setFilter] = useState<Filter>('all')
  const [query, setQuery] = useState('')
  const docs = run.documents
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    return docs.filter((d) => (filter === 'all' || d.status === filter) && (!q || `${d.identity} ${d.title}`.toLowerCase().includes(q)))
  }, [docs, filter, query])
  const [selectedId, setSelectedId] = useState<number | null>(() => (docs.find((d) => d.status !== 'ready') ?? docs[0])?.id ?? null)
  const selected = docs.find((d) => d.id === selectedId) ?? null
  const full = useRunDocuments(run.id, selectedId ? [selectedId] : [], selectedId !== null)
  const doc = full.data?.find((d) => d.id === selectedId)
  const [busy, setBusy] = useState(false)
  const stale = run.project_revision !== project.revision
  const position = selected ? visible.findIndex((d) => d.id === selected.id) : -1

  // Arrow keys step through the drafts.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName)) return
      if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
        const next = visible[position + 1]
        if (next) {
          e.preventDefault()
          setSelectedId(next.id)
        }
      }
      if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
        const prev = visible[position - 1]
        if (prev) {
          e.preventDefault()
          setSelectedId(prev.id)
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [visible, position])

  const refresh = () => {
    void client.invalidateQueries({ queryKey: keys.run(run.id) })
    void client.invalidateQueries({ queryKey: keys.runs(project.id) })
    void client.invalidateQueries({ queryKey: keys.project(project.id) })
  }

  async function approveAll() {
    const pending = run.summary.total - run.summary.ready
    const readyOnly = pending > 0
    if (readyOnly && !window.confirm(`${pending} document(s) are not ready. Approve the ${run.summary.ready} ready ones only?`)) return
    setBusy(true)
    try {
      await approveRun(run.id, { approved: true, ready_only: readyOnly })
      refresh()
      notify(readyOnly ? `Approved the ${run.summary.ready} ready documents.` : 'The batch is approved.')
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Could not approve.')
    } finally {
      setBusy(false)
    }
  }

  async function toggleDoc(d: DocBrief) {
    try {
      await approveDocument(d.id, !d.approved)
      refresh()
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Could not change approval.')
    }
  }

  const printUrl = (params: Record<string, string>) => `/studio/${project.id}/print?${new URLSearchParams({ run: String(run.id), ...params })}`
  const counts: Record<Filter, number> = { all: docs.length, ...run.summary } as Record<Filter, number>
  const printable = run.summary.ready + run.summary.needs_review

  return (
    <div className="grid h-full grid-cols-[320px_minmax(0,1fr)_340px]">
      {/* list */}
      <aside className="flex min-h-0 flex-col border-r bg-background">
        <div className="grid gap-3 border-b p-3">
          <div className="flex items-center gap-2">
            <select
              aria-label="Generation"
              value={run.id}
              onChange={(e) => onRun(Number(e.target.value))}
              className="h-8 min-w-0 flex-1 rounded-lg border bg-background px-2 text-sm font-medium"
            >
              {(runs.length ? runs : [run]).map((r) => (
                <option key={r.id} value={r.id}>
                  Generation {r.number} · {new Date(r.created_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}
                </option>
              ))}
            </select>
            {run.status === 'approved' && <BadgeCheck className="size-5 text-emerald-600" aria-label="Approved" />}
          </div>
          <div className="flex flex-wrap gap-1">
            {(['all', 'ready', 'needs_review', 'incomplete', 'blocked'] as Filter[]).map((f) =>
              f !== 'all' && counts[f] === 0 ? null : (
                <button
                  key={f}
                  type="button"
                  onClick={() => setFilter(f)}
                  aria-pressed={filter === f}
                  className={cn(
                    'flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 transition-colors',
                    filter === f ? 'bg-foreground text-background ring-foreground' : 'ring-border hover:bg-muted',
                  )}
                >
                  {f !== 'all' && <span className={cn('size-1.5 rounded-full', STATUS[f].dot)} />}
                  {f === 'all' ? 'All' : STATUS[f].label} {counts[f]}
                </button>
              ),
            )}
          </div>
          <label className="relative">
            <span className="sr-only">Find a document</span>
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find by name or identifier" className="h-8 w-full rounded-lg border pr-2 pl-8 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/40" />
          </label>
        </div>
        <ul className="min-h-0 flex-1 overflow-y-auto p-1.5" aria-label="Generated documents">
          {visible.map((d) => (
            <li key={d.id}>
              <button
                type="button"
                onClick={() => setSelectedId(d.id)}
                className={cn('flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left', d.id === selectedId ? 'bg-primary/10' : 'hover:bg-muted')}
              >
                <span className="w-7 text-right text-[11px] text-muted-foreground tabular-nums">{d.index}</span>
                <span className={cn('size-2 shrink-0 rounded-full', STATUS[d.status].dot)} title={STATUS[d.status].label} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{d.title || d.identity || `Document ${d.index}`}</span>
                  <span className="block truncate text-[11px] text-muted-foreground">
                    {d.identity || 'No identifier'}
                    {d.errors + d.warnings > 0 && ` · ${d.errors + d.warnings} problem${d.errors + d.warnings === 1 ? '' : 's'}`}
                  </span>
                </span>
                {d.approved && <BadgeCheck className="size-4 text-emerald-600" aria-label="Approved" />}
              </button>
            </li>
          ))}
          {visible.length === 0 && <li className="p-6 text-center text-sm text-muted-foreground">Nothing here.</li>}
        </ul>
      </aside>

      {/* preview */}
      <main className="flex min-h-0 min-w-0 flex-col">
        <div className="grid gap-2 p-3 pb-0">
          {stale && (
            <Banner tone="warn" icon={<RefreshCw />} action={<Button size="sm" onClick={onGenerate}><Sparkles /> Generate again</Button>}>
              The design or information has changed since these drafts were made.
            </Banner>
          )}
          <ReviewBanner run={run} />
          {(run.unmatched?.length ?? 0) > 0 && (
            <Banner tone="info" icon={<Info />}>
              {run.unmatched.map((u) => `${u.count} row${u.count === 1 ? '' : 's'} of ${run.sources.find((s) => String(s.id) === u.source)?.name ?? 'a source'} matched no document`).join(' · ')}
              . They were left out, not attached to anyone.
            </Banner>
          )}
        </div>
        <div className="flex items-center gap-2 px-4 py-2">
          <Button variant="ghost" size="icon-sm" aria-label="Previous document" disabled={position <= 0} onClick={() => setSelectedId(visible[position - 1]?.id ?? null)}>
            <ChevronLeft />
          </Button>
          <span className="text-xs text-muted-foreground tabular-nums">{position >= 0 ? `${position + 1} of ${visible.length}` : ''}</span>
          <Button variant="ghost" size="icon-sm" aria-label="Next document" disabled={position < 0 || position >= visible.length - 1} onClick={() => setSelectedId(visible[position + 1]?.id ?? null)}>
            <ChevronRight />
          </Button>
          <div className="ml-auto flex items-center gap-1.5">
            {selected && (
              <a className={buttonVariants({ variant: 'outline', size: 'sm' })} href={printUrl({ ids: String(selected.id) })} target="_blank" rel="noreferrer">
                <Printer /> This one
              </a>
            )}
            {printable > 0 ? (
              <a className={buttonVariants({ variant: 'outline', size: 'sm' })} href={printUrl({})} target="_blank" rel="noreferrer" title="Ready and needs-review documents; incomplete and blocked ones are left out">
                <Printer /> Print batch ({printable})
              </a>
            ) : (
              <Button variant="outline" size="sm" disabled>
                <Printer /> Print batch
              </Button>
            )}
            <a className={buttonVariants({ variant: 'outline', size: 'sm' })} href={`/api/documents/runs/${run.id}/export/`}>
              <Download /> Spreadsheet
            </a>
            {run.status === 'approved' ? (
              <Button variant="secondary" size="sm" disabled={busy} onClick={() => void approveRun(run.id, { approved: false }).then(refresh)}>
                Withdraw approval
              </Button>
            ) : (
              <Button size="sm" disabled={busy || run.summary.ready === 0} onClick={() => void approveAll()}>
                {busy ? <Loader2 className="animate-spin" /> : <BadgeCheck />} Approve batch
              </Button>
            )}
          </div>
        </div>
        <div className="min-h-0 flex-1">
          {selected ? (
            <FitPage template={bothSides(run.template)}>
              {doc ? (
                <div className="flex items-start" style={{ gap: `${SIDE_GAP}mm` }}>
                  {(run.template.back ? (['front', 'back'] as const) : (['front'] as const)).map((side) => (
                    <DocumentPage key={side} template={sideView(run.template, side)} mode="preview" values={doc.values} className="shrink-0 shadow-xl ring-1 ring-black/5" />
                  ))}
                </div>
              ) : (
                <Loader2 className="size-6 animate-spin text-primary" />
              )}
            </FitPage>
          ) : (
            <p className="p-10 text-center text-sm text-muted-foreground">Choose a document.</p>
          )}
        </div>
        {project.kind === 'result' && (
          <div className="mx-3 mb-3 flex items-center gap-3 rounded-xl border bg-background px-4 py-2.5 text-sm">
            <Award className="size-4 text-primary" />
            <span className="flex-1 text-muted-foreground">
              Results reach parents through the college’s publication workflow. Approving drafts here does not publish them.
            </span>
            <Link to="/results" className="font-medium text-primary hover:underline">
              Open Results
            </Link>
          </div>
        )}
      </main>

      {/* details */}
      <aside className="min-h-0 overflow-x-hidden overflow-y-auto border-l bg-background">
        {selected && <Details project={project} brief={selected} doc={doc} run={run} onToggle={() => void toggleDoc(selected)} onDesign={onDesign} />}
      </aside>
    </div>
  )
}

function Banner({ tone, icon, children, action }: { tone: 'warn' | 'info' | 'neutral'; icon: ReactNode; children: ReactNode; action?: ReactNode }) {
  return (
    <div
      className={cn(
        'flex items-center gap-3 rounded-xl px-4 py-2.5 text-sm [&>svg]:size-4 [&>svg]:shrink-0',
        tone === 'warn' ? 'bg-amber-50 text-amber-950 ring-1 ring-amber-200' : tone === 'info' ? 'bg-sky-50 text-sky-950 ring-1 ring-sky-200' : 'bg-muted text-muted-foreground',
      )}
    >
      {icon}
      <span className="flex-1">{children}</span>
      {action}
    </div>
  )
}

/** Says plainly whether a discrepancy review ran; it never implies a check that did not happen. */
function ReviewBanner({ run }: { run: RunDetail }) {
  const review = run.review ?? { state: 'not_connected' }
  if (review.state === 'completed') {
    const n = review.finding_count ?? 0
    return (
      <Banner tone={n ? 'warn' : 'info'} icon={<ShieldQuestion />}>
        Discrepancy review ({(review.engines ?? []).join(', ') || 'connected engine'}): {n ? `${n} finding${n === 1 ? '' : 's'}, shown with each document.` : 'no findings.'}
      </Banner>
    )
  }
  if (review.state === 'failed') {
    return (
      <Banner tone="warn" icon={<AlertTriangle />}>
        The discrepancy review could not run{review.error ? `: ${review.error}` : ''}. These drafts have not been reviewed.
      </Banner>
    )
  }
  return (
    <Banner tone="neutral" icon={<ShieldQuestion />}>
      Checked by generation safeguards only (missing, duplicate and ambiguous records, empty required fields). Not yet reviewed for discrepancies.
    </Banner>
  )
}

const SIDE_GAP = 6

/** The space a card takes with its two sides next to each other. */
function bothSides(t: Template): Template {
  return t.back ? { ...t, page: { ...t.page, width: t.page.width * 2 + SIDE_GAP } } : t
}

/** Scales a page to fit the space available, keeping its proportions. */
export function FitPage({ template, children, max = 2.5 }: { template: Template; children: ReactNode; max?: number }) {
  const box = useRef<HTMLDivElement>(null)
  const [scale, setScale] = useState(1)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const measure = () => {
      const w = template.page.width * MM_TO_PX
      const h = template.page.height * MM_TO_PX
      setScale(Math.max(0.1, Math.min(max, (el.clientWidth - 64) / w, (el.clientHeight - 64) / h)))
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [template.page.width, template.page.height, max])
  return (
    <div ref={box} className="flex h-full w-full items-center justify-center overflow-hidden">
      <div style={{ width: template.page.width * MM_TO_PX * scale, height: template.page.height * MM_TO_PX * scale }} className="flex items-center justify-center">
        <div style={{ transform: `scale(${scale})`, transformOrigin: 'center' }}>{children}</div>
      </div>
    </div>
  )
}

function Details({ project, brief, doc, run, onToggle, onDesign }: { project: Project; brief: DocBrief; doc: DocFull | undefined; run: RunDetail; onToggle: () => void; onDesign: () => void }) {
  const status = STATUS[brief.status]
  const sourceName = (id: string) => run.sources.find((s) => String(s.id) === id)?.name ?? (id === 'calc' ? 'Computed' : id === 'sys' ? 'System' : 'Source')
  const attributes = Object.entries(doc?.attributes ?? {})
  const columnName = (source: string, key: string) => sourceById(project, source)?.columns.find((c) => c.key === key)?.label ?? key
  const elementName = (id?: string) => (id ? allElements(run.template).find((e) => e.id === id)?.name : undefined)

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 p-4">
      <div>
        <p className="text-xs text-muted-foreground">Document {brief.index}</p>
        <h3 className="text-lg font-semibold tracking-tight">{brief.title || brief.identity || `Document ${brief.index}`}</h3>
        {brief.identity && <p className="text-sm text-muted-foreground">{brief.identity}</p>}
        <div className="mt-2 flex items-center gap-2">
          <span className={cn('rounded-full px-2.5 py-0.5 text-xs font-medium ring-1', status.chip)}>{status.label}</span>
          {brief.approved && (
            <span className="flex items-center gap-1 text-xs font-medium text-emerald-700">
              <BadgeCheck className="size-3.5" /> Approved
            </span>
          )}
        </div>
        <p className="mt-1.5 text-xs text-muted-foreground">{status.help}</p>
        <Button variant={brief.approved ? 'outline' : 'default'} size="sm" className="mt-3 w-full" disabled={brief.status === 'blocked' && !brief.approved} onClick={onToggle}>
          <BadgeCheck /> {brief.approved ? 'Withdraw approval' : 'Approve this document'}
        </Button>
      </div>

      {doc && doc.issues.length > 0 && (
        <section>
          <h4 className="mb-1.5 text-xs font-semibold tracking-wider text-muted-foreground uppercase">Problems</h4>
          <ul className="grid gap-1.5">
            {doc.issues.map((i, n) => (
              <li
                key={n}
                className={cn(
                  'flex gap-2 rounded-lg px-2.5 py-2 text-xs',
                  i.severity === 'error' ? 'bg-red-50 text-red-900' : i.severity === 'warning' ? 'bg-amber-50 text-amber-950' : 'bg-muted text-muted-foreground',
                )}
              >
                {i.severity === 'error' ? <CircleSlash className="mt-px size-3.5 shrink-0" /> : <AlertTriangle className="mt-px size-3.5 shrink-0" />}
                <span>
                  {i.message}
                  {elementName(i.element) && <span className="block opacity-70">On “{elementName(i.element)}”</span>}
                  {i.row && <span className="block opacity-70">Row {i.row}</span>}
                </span>
              </li>
            ))}
          </ul>
          <Button variant="ghost" size="sm" className="mt-1.5" onClick={onDesign}>
            <PenTool /> Fix in the design
          </Button>
        </section>
      )}

      {doc && (doc.findings_list?.length ?? 0) > 0 && (
        <section>
          <h4 className="mb-1.5 text-xs font-semibold tracking-wider text-muted-foreground uppercase">Discrepancy findings</h4>
          <ul className="grid gap-1.5">
            {doc.findings_list!.map((f, n) => (
              <li key={n} className="rounded-lg bg-violet-50 px-2.5 py-2 text-xs text-violet-950">
                <p>{f.message}</p>
                {f.evidence.map((ev, k) => (
                  <p key={k} className="mt-0.5 opacity-70">
                    {sourceName(ev.source)}
                    {ev.row ? `, row ${ev.row}` : ''}
                    {ev.column ? `, ${ev.column}` : ''}: {String(ev.value ?? '—')}
                  </p>
                ))}
                <p className="mt-0.5 text-[10px] opacity-60">{f.engine}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {attributes.length > 0 && (
        <section>
          <h4 className="mb-1.5 text-xs font-semibold tracking-wider text-muted-foreground uppercase">Where each value came from</h4>
          <dl className="grid gap-1">
            {attributes.map(([ref, a]) => (
              <div key={ref} className="rounded-lg px-2 py-1.5 hover:bg-muted/60">
                <dt className="flex items-center gap-2 text-xs">
                  <span className="min-w-0 flex-1 truncate font-medium">{refLabel(ref, project) || ref}</span>
                  {a.status !== 'ok' && <span className="rounded bg-amber-100 px-1 text-[10px] text-amber-800">{a.status}</span>}
                </dt>
                <dd className="truncate text-xs">{a.value === null || a.value === undefined || a.value === '' ? <span className="text-muted-foreground">—</span> : sampleText(a.value)}</dd>
                {a.provenance.length > 0 && (
                  <dd className="truncate text-[10px] text-muted-foreground">
                    {a.provenance
                      .slice(0, 3)
                      .map((p) => `${sourceName(p.source)}${p.row ? ` row ${p.row}` : ''}${p.column ? ` · ${columnName(p.source, p.column)}` : ''}`)
                      .join('; ')}
                    {a.provenance.length > 3 && ` +${a.provenance.length - 3}`}
                  </dd>
                )}
              </div>
            ))}
          </dl>
        </section>
      )}
    </div>
  )
}
