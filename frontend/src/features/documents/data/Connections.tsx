import { useCallback, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowRight, Check, DatabaseBackup, Equal, Lightbulb, Link2, Loader2, PenTool, Plus, Star, Trash2, X } from 'lucide-react'

import { Select } from '@/components/common'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

import { patchProject } from '../api'
import { sourceById } from '../fields'
import type { DataSource, Issue, LinkStat, Project, Readiness, Relationship, StudioMeta } from '../types'
import { newId } from '../studio/useEditor'
import { sourceIcon } from './sourceIcon'
import { SyncErpDialog } from './SyncErpDialog'

const MATCH_OPTIONS: { value: Relationship['match']; label: string }[] = [
  { value: 'normalized', label: 'Ignore case and extra spaces' },
  { value: 'exact', label: 'Exactly as written' },
  { value: 'loose', label: 'Also ignore punctuation and leading zeros' },
]

function defaultColumn(source: DataSource | undefined) {
  if (!source) return ''
  return (source.columns.find((c) => c.identifier && c.kind !== 'image') ?? source.columns.find((c) => c.kind !== 'image') ?? source.columns[0])?.key ?? ''
}

function columnLabel(project: Project, sourceId: number | string, key: string) {
  return sourceById(project, sourceId)?.columns.find((c) => c.key === key)?.label ?? key
}

/** Depth of each source from the primary, following links the way generation does. */
function layers(project: Project) {
  const depth = new Map<number, number>()
  const primary = project.primary_source
  if (primary === null) return { depth, many: new Set<number>() }
  depth.set(primary, 0)
  const many = new Set<number>()
  const queue = [primary]
  const used = new Set<string>()
  while (queue.length) {
    const current = queue.shift()!
    if (many.has(current)) continue
    for (const r of project.relationships) {
      if (used.has(r.id)) continue
      const far = r.left.source === current ? r.right.source : r.right.source === current ? r.left.source : null
      if (far === null) continue
      used.add(r.id)
      if (depth.has(far)) continue
      depth.set(far, depth.get(current)! + 1)
      if (r.cardinality === 'many') many.add(far)
      queue.push(far)
    }
  }
  return { depth, many }
}

export function Connections({
  project,
  meta,
  readiness,
  onProject,
  notify,
  onOpenSource,
  onDesign,
}: {
  project: Project
  meta: StudioMeta
  readiness: Readiness | undefined
  onProject: (p: Project) => void
  notify: (t: string) => void
  onOpenSource: (id: number) => void
  onDesign: () => void
}) {
  const [saving, setSaving] = useState(false)
  const [draft, setDraft] = useState<Relationship | null>(null)
  const [syncOpen, setSyncOpen] = useState(false)
  const ready = project.sources.filter((s) => s.status === 'ready')
  const primary = sourceById(project, project.primary_source)
  const stats = new Map((readiness?.links ?? []).map((l) => [l.relationship, l]))
  const { depth, many } = layers(project)
  const unlinked = ready.filter((s) => !depth.has(s.id))

  async function save(body: Record<string, unknown>, done?: string) {
    setSaving(true)
    try {
      const result = await patchProject(project.id, body)
      if ('sources' in result) onProject(result)
      if (done) notify(done)
      return true
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Could not save.')
      return false
    } finally {
      setSaving(false)
    }
  }

  const saveRelationships = (list: Relationship[], done?: string) => save({ relationships: list }, done)

  function startDraft(from?: { left: { source: string; column: string }; right: { source: string; column: string } }) {
    if (from) {
      const rel: Relationship = {
        id: newId('r'),
        left: { source: Number(from.left.source), column: from.left.column },
        right: { source: Number(from.right.source), column: from.right.column },
        cardinality: 'one',
        match: 'normalized',
      }
      void saveRelationships([...project.relationships, rel], 'Connected. Records are now matched by these columns.')
      return
    }
    const left = primary ?? ready[0]
    const right = unlinked.find((s) => s.id !== left?.id) ?? ready.find((s) => s.id !== left?.id)
    if (!left || !right) {
      notify('Add at least two sources to connect them.')
      return
    }
    setDraft({
      id: newId('r'),
      left: { source: left.id, column: (left.id === primary?.id && readiness?.identity_column) || defaultColumn(left) },
      right: { source: right.id, column: defaultColumn(right) },
      cardinality: 'one',
      match: 'normalized',
    })
  }

  if (ready.length === 0) {
    return <p className="p-10 text-center text-sm text-muted-foreground">Once a source has been read, you can choose how the documents are made from it here.</p>
  }

  return (
    <div className="mx-auto grid max-w-5xl gap-8 p-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">How your information fits together</h2>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
            Choose the list that decides who gets a document, then connect each other source to it by a column that means the same thing in both, such as a roll number. Records
            are matched only through these connections, never by row order or by guessing.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => setSyncOpen(true)}>
          <DatabaseBackup /> Sync to ERP
        </Button>
      </header>
      {syncOpen && <SyncErpDialog project={project} meta={meta} onProject={onProject} onClose={() => setSyncOpen(false)} notify={notify} />}

      {/* The primary source and how each document is identified */}
      <section className="rounded-2xl border bg-background p-5 shadow-sm">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
          <span className="flex size-8 items-center justify-center rounded-xl bg-amber-50 ring-1 ring-amber-200">
            <Star className="size-4 fill-amber-400 text-amber-400" />
          </span>
          <span>Make one document for every record of</span>
          <Select
            value={project.primary_source ?? ''}
            disabled={saving}
            onChange={(e) => void save({ primary_source: e.target.value ? Number(e.target.value) : null })}
            className="font-medium"
          >
            {project.primary_source === null && <option value="">Choose…</option>}
            {ready
              .filter((s) => s.kind !== 'photos')
              .map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
          </Select>
          {primary && (
            <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-medium text-primary">
              {readiness?.objects ?? primary.record_count} documents
            </span>
          )}
        </div>
        {primary && (
          <div className="mt-4 grid gap-3 border-t pt-4 sm:grid-cols-2">
            <label className="grid gap-1 text-sm">
              <span className="text-xs font-medium text-muted-foreground">Each document is identified by</span>
              <Select value={project.identity_column} disabled={saving} onChange={(e) => void save({ identity_column: e.target.value })}>
                <option value="">
                  Automatic{readiness?.identity_column ? ` (${columnLabel(project, primary.id, readiness.identity_column)})` : ' (the first connected column)'}
                </option>
                {primary.columns.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </Select>
              <span className="text-[11px] text-muted-foreground">Two records with the same value, or none, are flagged instead of being generated.</span>
            </label>
            <label className="grid gap-1 text-sm">
              <span className="text-xs font-medium text-muted-foreground">Name drafts by</span>
              <Select value={project.title_ref} disabled={saving} onChange={(e) => void save({ title_ref: e.target.value })}>
                <option value="">Automatic (a name column)</option>
                {primary.columns.map((c) => (
                  <option key={c.key} value={`${primary.id}.${c.key}`}>
                    {c.label}
                  </option>
                ))}
              </Select>
              <span className="text-[11px] text-muted-foreground">Shown in the drafts list so you can find a student quickly.</span>
            </label>
            {readiness && ((readiness.identity.identity_duplicate ?? 0) > 0 || (readiness.identity.identity_missing ?? 0) > 0) && (
              <p className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-900 sm:col-span-2">
                {readiness.identity.identity_duplicate ? `${readiness.identity.identity_duplicate} records share an identifier with another record. ` : ''}
                {readiness.identity.identity_missing ? `${readiness.identity.identity_missing} records have no identifier. ` : ''}
                These documents are blocked rather than generated with the wrong information. Correct the file and replace it.
              </p>
            )}
          </div>
        )}
      </section>

      {/* Visual map */}
      {primary && project.sources.length > 1 && <LinkMap project={project} depth={depth} many={many} stats={stats} unlinked={unlinked} onOpenSource={onOpenSource} />}

      {/* The connections themselves */}
      <section className="grid gap-3">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold">Connections</h3>
          {saving && <Loader2 className="size-3.5 animate-spin text-primary" />}
          <Button variant="outline" size="sm" className="ml-auto" disabled={ready.length < 2 || draft !== null} onClick={() => startDraft()}>
            <Plus /> Connect sources
          </Button>
        </div>
        {project.relationships.length === 0 && !draft && (
          <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
            {ready.length < 2 ? 'Only one source so far: every field comes from it, and no connection is needed.' : 'No connections yet. Sources that are not connected cannot fill any field.'}
          </p>
        )}
        {project.relationships.map((rel) => (
          <RelationshipCard
            key={rel.id}
            project={project}
            rel={rel}
            stat={stats.get(rel.id)}
            disabled={saving}
            issue={readiness?.config_issues.find((i) => i.relationship === rel.id)}
            onChange={(next) => void saveRelationships(project.relationships.map((r) => (r.id === rel.id ? next : r)))}
            onRemove={() => void saveRelationships(project.relationships.filter((r) => r.id !== rel.id), 'Connection removed.')}
          />
        ))}
        {draft && (
          <RelationshipCard
            project={project}
            rel={draft}
            isDraft
            disabled={saving}
            onChange={setDraft}
            onRemove={() => setDraft(null)}
            onConfirm={async () => {
              if (await saveRelationships([...project.relationships, draft], 'Connected. Records are now matched by these columns.')) setDraft(null)
            }}
          />
        )}
      </section>

      {readiness && readiness.suggestions.length > 0 && (
        <section className="grid gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <Lightbulb className="size-4 text-amber-500" /> Possible connections
          </h3>
          <p className="text-xs text-muted-foreground">These columns share many values. Nothing is connected until you confirm.</p>
          {readiness.suggestions.map((s, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2 rounded-xl border border-amber-200 bg-amber-50/50 px-3 py-2 text-sm">
              <Pill source={sourceById(project, s.left.source)} column={columnLabel(project, s.left.source, s.left.column)} />
              <Equal className="size-4 text-muted-foreground" />
              <Pill source={sourceById(project, s.right.source)} column={columnLabel(project, s.right.source, s.right.column)} />
              <span className="text-xs text-muted-foreground">{s.shared} shared values</span>
              <Button size="sm" variant="outline" className="ml-auto" disabled={saving} onClick={() => startDraft(s)}>
                <Link2 /> Connect
              </Button>
            </div>
          ))}
        </section>
      )}

      {primary && (
        <div className="flex items-center justify-between rounded-2xl bg-gradient-to-r from-indigo-50 to-violet-50 px-5 py-4">
          <p className="text-sm">
            Connected fields appear in the design’s <b>Fields</b> panel, ready to drag onto the page.
          </p>
          <Button onClick={onDesign}>
            <PenTool /> Back to the design <ArrowRight />
          </Button>
        </div>
      )}
    </div>
  )
}

function Pill({ source, column }: { source: DataSource | undefined; column: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-lg bg-background px-2 py-1 ring-1 ring-border">
      {source && sourceIcon(source, 'size-3.5')}
      <span className="text-muted-foreground">{source?.name ?? 'Removed'}</span>
      <span className="font-medium">{column}</span>
    </span>
  )
}

function RelationshipCard({
  project,
  rel,
  stat,
  issue,
  isDraft,
  disabled,
  onChange,
  onRemove,
  onConfirm,
}: {
  project: Project
  rel: Relationship
  stat?: LinkStat
  issue?: Issue
  isDraft?: boolean
  disabled: boolean
  onChange: (r: Relationship) => void
  onRemove: () => void
  onConfirm?: () => void
}) {
  const ready = project.sources.filter((s) => s.status === 'ready')
  const side = (key: 'left' | 'right') => {
    const value = rel[key]
    const source = sourceById(project, value.source)
    return (
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <Select
          aria-label="Source"
          value={value.source}
          disabled={disabled}
          onChange={(e) => {
            const s = sourceById(project, e.target.value)
            onChange({ ...rel, [key]: { source: Number(e.target.value), column: defaultColumn(s) } })
          }}
          className="w-full text-xs text-muted-foreground"
        >
          {!source && <option value={value.source}>Removed source</option>}
          {ready.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Column"
          value={value.column}
          disabled={disabled}
          onChange={(e) => onChange({ ...rel, [key]: { ...value, column: e.target.value } })}
          className="w-full font-medium"
        >
          {source && !source.columns.some((c) => c.key === value.column) && <option value={value.column}>{value.column} (missing)</option>}
          {source?.columns.map((c) => (
            <option key={c.key} value={c.key}>
              {c.label}
              {c.identifier ? ' · ID' : ''}
            </option>
          ))}
        </Select>
      </div>
    )
  }

  const totalDocs = stat ? stat.linked + stat.missing + stat.ambiguous + stat.collection + stat.unreachable : 0
  const linkedDocs = stat ? (stat.cardinality === 'many' ? stat.collection - stat.collection_empty : stat.linked) : 0
  const far = stat ? sourceById(project, stat.far_source) : undefined

  return (
    <div className={cn('rounded-2xl border bg-background p-4 shadow-sm', isDraft && 'border-primary/50 ring-2 ring-primary/15', issue?.severity === 'error' && 'border-red-200')}>
      <div className="flex items-start gap-3">
        {side('left')}
        <div className="flex flex-col items-center pt-5">
          <span className="rounded-full bg-primary/10 px-2 py-1 text-[11px] font-semibold text-primary">is the same as</span>
        </div>
        {side('right')}
        <Button variant="ghost" size="icon-sm" aria-label={isDraft ? 'Cancel' : 'Remove connection'} className="mt-5" disabled={disabled} onClick={onRemove}>
          {isDraft ? <X /> : <Trash2 />}
        </Button>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
        <label className="flex items-center gap-1.5">
          <span className="text-muted-foreground">Matching records per document</span>
          <Select value={rel.cardinality} disabled={disabled} onChange={(e) => onChange({ ...rel, cardinality: e.target.value as Relationship['cardinality'] })} className="h-7 text-xs">
            <option value="one">One (e.g. a student’s details)</option>
            <option value="many">Several (e.g. each subject or exam)</option>
          </Select>
        </label>
        <label className="flex items-center gap-1.5">
          <span className="text-muted-foreground">Compare</span>
          <Select value={rel.match} disabled={disabled} onChange={(e) => onChange({ ...rel, match: e.target.value as Relationship['match'] })} className="h-7 text-xs">
            {MATCH_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </label>
        {isDraft && (
          <Button size="sm" className="ml-auto" disabled={disabled || !rel.left.column || !rel.right.column || rel.left.source === rel.right.source} onClick={onConfirm}>
            <Check /> Connect
          </Button>
        )}
      </div>

      {isDraft && rel.left.source === rel.right.source && <p className="mt-2 text-xs text-red-700">Pick columns from two different sources.</p>}
      {issue && (
        <p className={cn('mt-3 rounded-lg px-3 py-2 text-xs', issue.severity === 'error' ? 'bg-red-50 text-red-900' : issue.severity === 'warning' ? 'bg-amber-50 text-amber-900' : 'bg-muted text-muted-foreground')}>
          {issue.message}
        </p>
      )}

      {stat && totalDocs > 0 && (
        <div className="mt-3 border-t pt-3">
          <div className="flex h-1.5 overflow-hidden rounded-full bg-muted">
            <div className="bg-emerald-500" style={{ width: `${(linkedDocs / totalDocs) * 100}%` }} />
            <div className="bg-red-500" style={{ width: `${(stat.ambiguous / totalDocs) * 100}%` }} />
            <div className="bg-amber-400" style={{ width: `${((stat.missing + (stat.cardinality === 'many' ? stat.collection_empty : 0)) / totalDocs) * 100}%` }} />
          </div>
          <p className="mt-1.5 flex flex-wrap gap-x-3 text-xs text-muted-foreground">
            {stat.cardinality === 'many' ? (
              <>
                <Stat tone="good">
                  {stat.collection_records} records shared across {stat.collection - stat.collection_empty} documents
                </Stat>
                {stat.collection_empty > 0 && <Stat tone="warn">{stat.collection_empty} documents have none</Stat>}
              </>
            ) : (
              <>
                <Stat tone="good">
                  {stat.linked} of {totalDocs} documents found their record in {far?.name}
                </Stat>
                {stat.missing > 0 && <Stat tone="warn">{stat.missing} not found</Stat>}
                {stat.ambiguous > 0 && <Stat tone="bad">{stat.ambiguous} matched several records, so none is used</Stat>}
              </>
            )}
            {stat.unreachable > 0 && <Stat tone="warn">{stat.unreachable} could not be followed</Stat>}
          </p>
          {stat.unmatched_rows > 0 && (
            <p className="mt-1 text-xs text-amber-800">
              {stat.unmatched_rows} row{stat.unmatched_rows === 1 ? '' : 's'} of {far?.name} match no document
              {stat.unmatched_sample.length > 0 && <> (row {stat.unmatched_sample.join(', ')}{stat.unmatched_rows > stat.unmatched_sample.length ? '…' : ''})</>}.
            </p>
          )}
        </div>
      )}
    </div>
  )
}

function Stat({ tone, children }: { tone: 'good' | 'warn' | 'bad'; children: ReactNode }) {
  return (
    <span className="flex items-center gap-1">
      <span className={cn('size-1.5 rounded-full', tone === 'good' ? 'bg-emerald-500' : tone === 'warn' ? 'bg-amber-400' : 'bg-red-500')} />
      {children}
    </span>
  )
}

// -- the map ------------------------------------------------------------------------------

interface Edge {
  id: string
  d: string
  x: number
  y: number
  label: string
  tone: 'good' | 'warn' | 'bad' | 'idle'
  many: boolean
  end: boolean
}

function LinkMap({
  project,
  depth,
  many,
  stats,
  unlinked,
  onOpenSource,
}: {
  project: Project
  depth: Map<number, number>
  many: Set<number>
  stats: Map<string, LinkStat>
  unlinked: DataSource[]
  onOpenSource: (id: number) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const nodes = useRef(new Map<number, HTMLElement>())
  const [edges, setEdges] = useState<Edge[]>([])
  const maxDepth = Math.max(0, ...depth.values())
  const columns: DataSource[][] = Array.from({ length: maxDepth + 1 }, () => [])
  for (const s of project.sources) {
    const d = depth.get(s.id)
    if (d !== undefined) columns[d]?.push(s)
  }

  const measure = useCallback(() => {
    const root = box.current
    if (!root) return
    const origin = root.getBoundingClientRect()
    const out: Edge[] = []
    for (const r of project.relationships) {
      const a = nodes.current.get(r.left.source)
      const b = nodes.current.get(r.right.source)
      if (!a || !b) continue
      let ra = a.getBoundingClientRect()
      let rb = b.getBoundingClientRect()
      if (ra.left > rb.left) [ra, rb] = [rb, ra]
      const x1 = ra.right - origin.left
      const y1 = ra.top + ra.height / 2 - origin.top
      const x2 = rb.left - origin.left
      const y2 = rb.top + rb.height / 2 - origin.top
      const mid = (x1 + x2) / 2
      const stat = stats.get(r.id)
      const tone: Edge['tone'] = !stat ? 'idle' : stat.ambiguous ? 'bad' : stat.missing || stat.collection_empty ? 'warn' : 'good'
      out.push({
        id: r.id,
        d: x2 > x1 + 4 ? `M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}` : `M${ra.left + ra.width / 2 - origin.left},${ra.bottom - origin.top} L${rb.left + rb.width / 2 - origin.left},${rb.top - origin.top}`,
        // Labels sit beside the far end of their line, so lines that share a
        // start never stack their labels on top of each other.
        x: x2 > x1 + 4 ? x2 - 8 : ra.left + ra.width / 2 - origin.left,
        y: x2 > x1 + 4 ? y2 - 12 : (ra.bottom + rb.top) / 2 - origin.top,
        end: x2 > x1 + 4,
        label: `${columnLabel(project, r.left.source, r.left.column)} = ${columnLabel(project, r.right.source, r.right.column)}`,
        tone,
        many: r.cardinality === 'many',
      })
    }
    setEdges(out)
  }, [project, stats])

  useLayoutEffect(() => {
    measure()
    const root = box.current
    if (!root) return
    const observer = new ResizeObserver(measure)
    observer.observe(root)
    return () => observer.disconnect()
  }, [measure])

  const register = (id: number) => (el: HTMLElement | null) => {
    if (el) nodes.current.set(id, el)
    else nodes.current.delete(id)
  }

  const TONE = { good: '#10b981', warn: '#f59e0b', bad: '#ef4444', idle: '#94a3b8' }

  return (
    <section ref={box} className="relative overflow-x-auto rounded-2xl border bg-[radial-gradient(circle,#e2e8f0_1px,transparent_1px)] [background-size:16px_16px] p-6">
      <svg className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
        {edges.map((e) => (
          <path key={e.id} d={e.d} fill="none" stroke={TONE[e.tone]} strokeWidth={2} strokeDasharray={e.many ? '6 4' : undefined} />
        ))}
      </svg>
      <div className="relative flex min-w-max items-start gap-40">
        {columns.map((col, i) => (
          <div key={i} className="grid gap-4">
            <p className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">{i === 0 ? 'Documents come from' : i === 1 ? 'Connected' : 'Through them'}</p>
            {col.map((s) => (
              <Node key={s.id} source={s} primary={i === 0} many={many.has(s.id)} nodeRef={register(s.id)} onClick={() => onOpenSource(s.id)} />
            ))}
          </div>
        ))}
        {unlinked.length > 0 && (
          <div className="grid gap-4">
            <p className="text-[11px] font-semibold tracking-wider text-amber-700 uppercase">Not connected yet</p>
            {unlinked.map((s) => (
              <Node key={s.id} source={s} unlinked nodeRef={register(s.id)} onClick={() => onOpenSource(s.id)} />
            ))}
          </div>
        )}
      </div>
      {edges.map((e) => (
        <span
          key={e.id}
          style={{ left: e.x, top: e.y }}
          className={cn(
            'pointer-events-none absolute z-10 max-w-56 -translate-y-1/2 truncate rounded-full border bg-background px-2 py-0.5 text-[10px] font-medium shadow-sm',
            e.end ? '-translate-x-full' : '-translate-x-1/2',
          )}
        >
          {e.label}
          {e.many && <span className="ml-1 text-sky-700">· several</span>}
        </span>
      ))}
    </section>
  )
}

function Node({ source, primary, many, unlinked, nodeRef, onClick }: { source: DataSource; primary?: boolean; many?: boolean; unlinked?: boolean; nodeRef: (el: HTMLElement | null) => void; onClick: () => void }) {
  return (
    <button
      ref={nodeRef}
      type="button"
      onClick={onClick}
      className={cn(
        'flex w-52 items-center gap-2.5 rounded-xl border bg-background px-3 py-2.5 text-left shadow-sm transition-shadow hover:shadow-md',
        primary && 'border-amber-300 ring-2 ring-amber-100',
        unlinked && 'border-dashed opacity-80',
      )}
    >
      {sourceIcon(source)}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{source.name}</span>
        <span className="block text-[11px] text-muted-foreground">
          {source.record_count} records{many ? ' · several per document' : ''}
        </span>
      </span>
      {primary && <Star className="size-3.5 fill-amber-400 text-amber-400" />}
    </button>
  )
}
