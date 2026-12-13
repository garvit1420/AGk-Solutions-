/**
 * Data contracts of the document studio, mirroring apps/documents on the server.
 *
 * Template geometry is in millimetres and font sizes in points, so a template
 * prints at its real size. Attribute references are strings:
 *   "<sourceId>.<columnKey>"  a column of an information source
 *   "calc.<id>"               a computed field
 *   "sys.serial|today|count"  values the system supplies
 */

export type DocumentKind = 'id_card' | 'admit_card' | 'result' | 'other'
export type ElementType = 'text' | 'image' | 'shape' | 'table'
export type ElementRole = 'static' | 'variable' | 'computed' | 'repeating'

export interface ElementStyle {
  fontSize?: number
  fontWeight?: number
  italic?: boolean
  underline?: boolean
  uppercase?: boolean
  color?: string
  align?: 'left' | 'center' | 'right' | 'justify'
  valign?: 'top' | 'middle' | 'bottom'
  lineHeight?: number
  letterSpacing?: number
  fontFamily?: string
  fontName?: string
  background?: string
  borderColor?: string
  borderWidth?: number
  borderRadius?: number
  borderSides?: string
  padding?: number
  opacity?: number
  // tables
  headerBackground?: string
  headerColor?: string
  stripe?: string
}

export interface TableColumn {
  id: string
  header: string
  width?: number
  align?: 'left' | 'center' | 'right'
  bind?: string | null
}

export interface TableCell {
  text?: string
  bind?: string | null
  variable?: boolean
  sample?: string
  required?: boolean
}

export interface TableRow {
  id: string
  cells: TableCell[]
}

export interface TableSpec {
  mode: 'fixed' | 'repeat'
  columns: TableColumn[]
  rows?: TableRow[]
  collection?: { source: string | number | null; scope: 'related' | 'all'; sort?: string }
  sample_rows?: string[][]
}

export interface TemplateElement {
  id: string
  type: ElementType
  name?: string
  x: number
  y: number
  w: number
  h: number
  rotation?: number
  role: ElementRole
  locked?: boolean
  hidden?: boolean
  text?: string
  prefix?: string
  suffix?: string
  bind?: string | null
  tokens?: Record<string, string | null>
  required?: boolean
  format?: string
  src?: { asset?: number; builtin?: string }
  fit?: 'cover' | 'contain'
  shape?: 'rect' | 'ellipse'
  table?: TableSpec
  style: ElementStyle
}

export interface DetectedText {
  id: string
  text: string
  x: number
  y: number
  w: number
  h: number
  fontSize: number
}

export interface PageLook {
  background?: string
  backgroundAsset?: number
  /** 0–1; the page colour shows through a faded image. */
  backgroundOpacity?: number
}

export interface Template {
  version?: number
  page: { width: number; height: number; radius?: number } & PageLook
  elements: TemplateElement[]
  /** The other side of a card; same size as the front. */
  back?: PageLook & { elements: TemplateElement[] }
  import?: { kind: 'pdf' | 'docx'; file: string; detected?: DetectedText[]; used?: string[] }
}

export interface SourceColumn {
  key: string
  label: string
  kind: 'text' | 'number' | 'date' | 'image' | 'empty'
  filled: number
  unique: number
  samples: unknown[]
  identifier: boolean
}

export interface DataSource {
  id: number
  name: string
  kind: 'spreadsheet' | 'photos' | 'school' | 'document'
  status: 'ready' | 'failed' | 'unsupported'
  message: string
  original_filename: string
  extractor: string
  options: { sheet?: string; sheet_names?: string[]; header_row?: number; keep_serial_rows?: boolean; skipped_rows?: number[]; skipped_count?: number; methods?: string[]; dataset?: string; describe?: string; params?: Record<string, unknown> }
  columns: SourceColumn[]
  record_count: number
  extracted_at: string | null
  has_file: boolean
}

export interface SourceRecords extends DataSource {
  total: number
  offset: number
  records: Record<string, unknown>[]
}

export interface Relationship {
  id: string
  left: { source: number; column: string }
  right: { source: number; column: string }
  cardinality: 'one' | 'many'
  match: 'exact' | 'normalized' | 'loose'
}

export type ComputedOp = 'sum' | 'average' | 'percent' | 'grade' | 'result' | 'concat' | 'count' | 'rank'

export interface ComputedField {
  id: string
  label: string
  op: ComputedOp
  inputs: string[]
  params: {
    max?: number | string
    max_ref?: string
    decimals?: number
    pass_percent?: number
    pass_text?: string
    fail_text?: string
    separator?: string
    source?: string
    bands?: { min: number; grade: string }[]
  }
}

export interface RunReview {
  state: 'not_connected' | 'completed' | 'failed'
  engines?: string[]
  finding_count?: number
  batch_findings?: Finding[]
  error?: string
}

export interface RunSummary {
  id: number
  number: number
  status: 'draft' | 'approved'
  project_revision: number
  summary: { total: number; ready: number; needs_review: number; incomplete: number; blocked: number }
  review: RunReview
  created_at: string
  created_by: string | null
  approved_at: string | null
  approved_by: string | null
}

export interface Project {
  id: number
  name: string
  kind: DocumentKind
  kind_label: string
  template: Template
  template_origin: string
  primary_source: number | null
  identity_column: string
  title_ref: string
  relationships: Relationship[]
  computed_fields: ComputedField[]
  settings: Record<string, unknown>
  revision: number
  sources: DataSource[]
  latest_run: RunSummary | null
  created_at: string
  updated_at: string
  import_notes?: string[]
}

export interface ProjectListItem {
  id: number
  name: string
  kind: DocumentKind
  kind_label: string
  template: Template
  source_count: number
  updated_at: string
  created_by: string | null
  latest_run: RunSummary | null
}

export interface Starter {
  key: string
  kind: DocumentKind | null
  name: string
  description: string
  template: Template
}

export interface StudioMeta {
  kinds: { value: DocumentKind; label: string }[]
  starters: Starter[]
  default_starter: Record<DocumentKind, string>
  back_layouts: Record<'portrait' | 'landscape', PageLook & { width: number; height: number; elements: TemplateElement[] }>
  capabilities: { docx_editable: boolean; docx_appearance: boolean; pdf: boolean }
  accepted_extensions: string[]
  school_datasets: { key: string; label: string; description: string; needs_term: boolean }[]
  terms: { id: number; name: string; scheme: string }[]
  sections: { id: number; label: string }[]
  school: { name: string; city: string; board: string }
  review_connected: boolean
}

export interface Issue {
  code: string
  severity: 'error' | 'warning' | 'info'
  message: string
  element?: string
  attribute?: string
  source?: string
  row?: number
  relationship?: string
}

export interface Finding {
  code: string
  severity: 'blocker' | 'warning' | 'info'
  message: string
  object_index: number | null
  attribute: string | null
  evidence: { source: string; row: number | null; column: string | null; value: unknown }[]
  engine: string
}

export interface LinkStat {
  relationship: string
  far_source: string
  cardinality: 'one' | 'many'
  linked: number
  missing: number
  ambiguous: number
  collection: number
  collection_records: number
  collection_empty: number
  unreachable: number
  unmatched_rows: number
  unmatched_sample: number[]
}

export interface Readiness {
  revision: number
  primary_source: string | null
  identity_column: string | null
  objects: number
  blocked_objects: number
  identity: { identity_missing?: number; identity_duplicate?: number }
  config_issues: Issue[]
  can_generate: boolean
  completeness: { total: number; bound: number; elements: { id: string; name: string; state: 'bound' | 'unbound' | 'broken'; required: boolean }[] }
  reachable: string[]
  collections: string[]
  links: LinkStat[]
  suggestions: { left: { source: string; column: string }; right: { source: string; column: string }; shared: number }[]
  review_connected: boolean
}

export type DocStatus = 'ready' | 'needs_review' | 'incomplete' | 'blocked'

export interface DocBrief {
  id: number
  index: number
  identity: string
  title: string
  status: DocStatus
  primary_row: number
  approved: boolean
  excluded: boolean
  errors: number
  warnings: number
  findings: number
}

export interface ResolvedElementValue {
  text?: string
  asset?: number
  rows?: string[][]
  cells?: Record<string, { text: string; status: string; note?: string }>
  status: string
  note?: string
}

export interface DocFull extends DocBrief {
  values: Record<string, ResolvedElementValue>
  issues: Issue[]
  findings_list?: Finding[]
  attributes: Record<string, { value: unknown; status: string; provenance: { source: string; row: number | null; column: string | null }[]; note: string }>
  links: Record<string, { source: string; status: string; rows: number[]; key: unknown }>
}

export interface RunDetail extends RunSummary {
  project: { id: number; name: string; kind: DocumentKind; revision: number }
  template: Template
  sources: { id: number; name: string; kind: string; file: string; records: number }[]
  unmatched: { source: string; column: string; rows: number[]; count: number }[]
  config_issues: Issue[]
  documents: DocBrief[]
}
