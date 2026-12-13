import type { ComputedField, DataSource, Project, Readiness, TemplateElement } from './types'

/** One attribute that can be bound to a template element. */
export interface FieldOption {
  ref: string
  label: string
  group: string
  groupId: string
  kind: string
  sample?: unknown
  /** A source linked with "many records per document": usable in tables only. */
  collection?: boolean
  /** Not connected to the primary source yet. */
  unreachable?: boolean
}

export const SYSTEM_FIELDS: FieldOption[] = [
  { ref: 'sys.serial', label: 'Document number', group: 'System', groupId: 'sys', kind: 'number', sample: 1 },
  { ref: 'sys.today', label: 'Date of generation', group: 'System', groupId: 'sys', kind: 'date', sample: '12/12/2026' },
  { ref: 'sys.count', label: 'Documents in batch', group: 'System', groupId: 'sys', kind: 'number', sample: 120 },
]

export const OP_LABELS: Record<ComputedField['op'], string> = {
  sum: 'Total',
  average: 'Average',
  percent: 'Percentage',
  grade: 'Grade',
  result: 'Pass / fail',
  concat: 'Join text',
  count: 'Count records',
  rank: 'Rank',
}

export function fieldCatalogue(project: Project, readiness?: Readiness): FieldOption[] {
  const out: FieldOption[] = []
  const reachable = new Set(readiness?.reachable ?? [])
  const collections = new Set(readiness?.collections ?? [])
  const sources = [...project.sources].sort((a, b) =>
    a.id === project.primary_source ? -1 : b.id === project.primary_source ? 1 : 0,
  )
  for (const s of sources) {
    if (s.status !== 'ready') continue
    for (const c of s.columns) {
      out.push({
        ref: `${s.id}.${c.key}`,
        label: c.label,
        group: s.name,
        groupId: String(s.id),
        kind: c.kind,
        sample: c.samples[0],
        collection: collections.has(String(s.id)),
        unreachable: readiness ? !reachable.has(String(s.id)) : false,
      })
    }
  }
  for (const c of project.computed_fields) {
    out.push({ ref: `calc.${c.id}`, label: c.label || OP_LABELS[c.op], group: 'Computed', groupId: 'calc', kind: 'computed' })
  }
  return [...out, ...SYSTEM_FIELDS]
}

export function refLabel(ref: string | null | undefined, project: Project): string {
  if (!ref) return ''
  const [head, ...rest] = ref.split('.')
  const key = rest.join('.')
  if (head === 'calc') {
    const c = project.computed_fields.find((f) => f.id === key)
    return c ? c.label || OP_LABELS[c.op] : 'Deleted computed field'
  }
  if (head === 'sys') return SYSTEM_FIELDS.find((f) => f.ref === ref)?.label ?? key
  const source = project.sources.find((s) => String(s.id) === head)
  const column = source?.columns.find((c) => c.key === key)
  if (!source) return 'Removed source'
  return `${source.name} · ${column?.label ?? key}`
}

export function sourceById(project: Project, id: string | number | null | undefined): DataSource | undefined {
  return project.sources.find((s) => String(s.id) === String(id))
}

export type BindState = 'static' | 'bound' | 'unbound'

/** Whether an element takes information, and whether it is connected yet. */
export function bindState(el: TemplateElement): BindState {
  if (el.type === 'table') {
    const table = el.table
    if (!table) return 'static'
    if (table.mode === 'repeat') return table.collection?.source ? 'bound' : 'unbound'
    const cells = (table.rows ?? []).flatMap((r) => r.cells).filter((c) => c.variable || c.bind)
    if (!cells.length) return 'static'
    return cells.every((c) => c.bind) ? 'bound' : 'unbound'
  }
  if (el.role !== 'variable' && el.role !== 'computed') return 'static'
  if (el.tokens && Object.keys(el.tokens).length) {
    return Object.values(el.tokens).every(Boolean) ? 'bound' : 'unbound'
  }
  return el.bind ? 'bound' : 'unbound'
}

export function sampleText(value: unknown): string {
  if (value === null || value === undefined) return ''
  const text = String(value)
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text)
  if (iso) return `${iso[3]}/${iso[2]}/${iso[1]}`
  if (text.startsWith('asset:')) return 'Photo'
  return text
}
