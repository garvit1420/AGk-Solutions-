import { useRef } from 'react'
import type { ReactNode } from 'react'
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  ArrowDownToLine,
  ArrowUpToLine,
  Bold,
  Calculator,
  CheckCircle2,
  ChevronsDown,
  ChevronsUp,
  CircleDashed,
  Copy,
  Eye,
  EyeOff,
  ImageUp,
  Italic,
  Lock,
  Plus,
  Repeat,
  Sparkles,
  Trash2,
  Underline,
  Unlock,
  Variable,
  X,
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

import type { FieldOption } from '../fields'
import { bindState } from '../fields'
import type { ComputedField, ElementRole, Project, Readiness, TemplateElement } from '../types'
import { ColorField, FieldPicker, NumberField, Row, Section, Segmented, SelectField, Swatches, TextField, Toggle } from './controls'
import { prefixFromBlank } from './elements'
import type { Editor } from './useEditor'
import { newId } from './useEditor'

const PAGE_PRESETS = [
  { label: 'ID card — portrait (54 × 85.6)', w: 54, h: 85.6 },
  { label: 'ID card — landscape (85.6 × 54)', w: 85.6, h: 54 },
  { label: 'A4 portrait (210 × 297)', w: 210, h: 297 },
  { label: 'A4 landscape (297 × 210)', w: 297, h: 210 },
  { label: 'A5 landscape (210 × 148)', w: 210, h: 148 },
  { label: 'A5 portrait (148 × 210)', w: 148, h: 210 },
  { label: 'A6 landscape (148 × 105)', w: 148, h: 105 },
  { label: 'Letter (215.9 × 279.4)', w: 215.9, h: 279.4 },
]

const FORMATS = [
  { value: 'auto', label: 'As in source' },
  { value: 'upper', label: 'UPPER CASE' },
  { value: 'title', label: 'Title Case' },
  { value: 'lower', label: 'lower case' },
  { value: 'date', label: 'Date 12/05/2014' },
  { value: 'date_long', label: 'Date 12 May 2014' },
  { value: 'number0', label: 'Whole number' },
  { value: 'number2', label: 'Two decimals' },
]

interface InspectorProps {
  editor: Editor
  project: Project
  fields: FieldOption[]
  readiness?: Readiness
  onComputed: (field: ComputedField | null, bindTo?: { element: string; cell?: { row: string; col: number } }) => void
  onUploadImage: (file: File) => Promise<number | null>
  onCreateComputed: (fields: ComputedField[]) => Promise<void>
  notify: (message: string) => void
}

export function Inspector(props: InspectorProps) {
  const { editor } = props
  if (editor.selected.length === 0) return <PageInspector {...props} />
  if (editor.selected.length > 1) return <MultiInspector {...props} />
  const el = editor.selected[0]
  if (!el) return null
  return <ElementInspector key={el.id} {...props} el={el} />
}

// -- page -----------------------------------------------------------------------------

function PageInspector({ editor, onUploadImage, readiness }: InspectorProps) {
  const { page } = editor.template
  const preset = PAGE_PRESETS.find((p) => p.w === page.width && p.h === page.height)
  const upload = useRef<HTMLInputElement>(null)
  const completeness = readiness?.completeness
  return (
    <div>
      <Section title="Mapping">
        {completeness ? (
          <Completeness completeness={completeness} onSelect={(id) => editor.select([id])} />
        ) : (
          <p className="text-xs text-muted-foreground">Checking…</p>
        )}
      </Section>
      <Section title="Page">
        <Row label="Size">
          <SelectField
            label="Page size"
            value={preset ? preset.label : 'custom'}
            onChange={(v) => {
              const p = PAGE_PRESETS.find((x) => x.label === v)
              if (p) editor.setPage({ width: p.w, height: p.h })
            }}
            options={[...PAGE_PRESETS.map((p) => ({ value: p.label, label: p.label })), { value: 'custom', label: 'Custom size' }]}
          />
        </Row>
        <Row label="Width × height">
          <div className="flex items-center gap-1.5">
            <NumberField label="Width" value={page.width} onChange={(width) => editor.setPage({ width })} suffix="mm" min={10} max={1200} step={1} />
            <NumberField label="Height" value={page.height} onChange={(height) => editor.setPage({ height })} suffix="mm" min={10} max={1200} step={1} />
          </div>
        </Row>
        <Row label="Background">
          <ColorField label="Page background" value={page.background} onChange={(background) => editor.setPage({ background })} />
        </Row>
        <Row label="Corners">
          <NumberField label="Corner radius" value={page.radius ?? 0} onChange={(radius) => editor.setPage({ radius })} suffix="mm" min={0} step={0.5} />
        </Row>
        {page.backgroundAsset && (
          <Row label="Image opacity">
            <NumberField
              label="Page image opacity"
              value={Math.round((page.backgroundOpacity ?? 1) * 100)}
              onChange={(v) => editor.setPage({ backgroundOpacity: v / 100 })}
              suffix="%"
              min={0}
              max={100}
              step={5}
            />
          </Row>
        )}
        <Row label="Page image" hint="A full-page image behind everything, e.g. a scanned or imported design.">
          <div className="flex gap-1.5">
            <Button variant="outline" size="sm" onClick={() => upload.current?.click()}>
              <ImageUp /> {page.backgroundAsset ? 'Replace' : 'Upload'}
            </Button>
            {page.backgroundAsset && (
              <Button variant="ghost" size="sm" onClick={() => editor.setPage({ backgroundAsset: undefined })}>
                Remove
              </Button>
            )}
          </div>
          <input
            ref={upload}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="sr-only"
            onChange={async (e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (!file) return
              const id = await onUploadImage(file)
              if (id) editor.setPage({ backgroundAsset: id })
            }}
          />
        </Row>
      </Section>
      <Section title="Tips">
        <ul className="grid gap-1.5 text-xs text-muted-foreground">
          <li>Drag a field from the left onto an element to connect it, or onto the page to add it.</li>
          <li>Double-click text to edit it. Hold Shift to select several elements.</li>
          <li>Arrow keys nudge by 0.5 mm (Shift: 5 mm). Ctrl+D duplicates, Ctrl+Z undoes.</li>
        </ul>
      </Section>
    </div>
  )
}

export function Completeness({ completeness, onSelect }: { completeness: NonNullable<Readiness['completeness']>; onSelect: (id: string) => void }) {
  const { total, bound, elements } = completeness
  const pct = total ? Math.round((bound / total) * 100) : 100
  return (
    <div className="grid gap-2">
      <div className="flex items-baseline justify-between">
        <span className="text-sm font-medium">
          {bound} of {total} fields connected
        </span>
        <span className={cn('text-xs font-semibold', pct === 100 ? 'text-emerald-600' : 'text-amber-600')}>{pct}%</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
        <div className={cn('h-full rounded-full transition-all', pct === 100 ? 'bg-emerald-500' : 'bg-gradient-to-r from-amber-400 to-violet-500')} style={{ width: `${pct}%` }} />
      </div>
      <ul className="mt-1 grid gap-0.5">
        {elements.map((e) => (
          <li key={e.id}>
            <button type="button" onClick={() => onSelect(e.id)} className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left text-xs hover:bg-muted">
              {e.state === 'bound' ? (
                <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600" />
              ) : (
                <CircleDashed className={cn('size-3.5 shrink-0', e.state === 'broken' ? 'text-red-600' : 'text-amber-600')} />
              )}
              <span className="min-w-0 flex-1 truncate">{e.name}</span>
              <span className="text-muted-foreground">{e.state === 'bound' ? '' : e.state === 'broken' ? 'broken' : e.required ? 'required' : 'optional'}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

// -- several elements --------------------------------------------------------------------

function MultiInspector({ editor }: InspectorProps) {
  const ids = editor.selection
  const els = editor.selected
  function align(kind: 'left' | 'center' | 'right' | 'top' | 'middle' | 'bottom') {
    const minX = Math.min(...els.map((e) => e.x))
    const maxX = Math.max(...els.map((e) => e.x + e.w))
    const minY = Math.min(...els.map((e) => e.y))
    const maxY = Math.max(...els.map((e) => e.y + e.h))
    editor.update(ids, (e) => {
      if (kind === 'left') return { x: minX }
      if (kind === 'right') return { x: maxX - e.w }
      if (kind === 'center') return { x: Math.round(((minX + maxX) / 2 - e.w / 2) * 10) / 10 }
      if (kind === 'top') return { y: minY }
      if (kind === 'bottom') return { y: maxY - e.h }
      return { y: Math.round(((minY + maxY) / 2 - e.h / 2) * 10) / 10 }
    })
  }
  return (
    <div>
      <Section title={`${els.length} elements selected`}>
        <div className="grid grid-cols-3 gap-1.5">
          {(['left', 'center', 'right', 'top', 'middle', 'bottom'] as const).map((k) => (
            <Button key={k} variant="outline" size="sm" onClick={() => align(k)} className="capitalize">
              {k}
            </Button>
          ))}
        </div>
        <div className="flex gap-1.5">
          <Button variant="outline" size="sm" onClick={() => editor.duplicate(ids)}>
            <Copy /> Duplicate
          </Button>
          <Button variant="destructive" size="sm" onClick={() => editor.remove(ids)}>
            <Trash2 /> Delete
          </Button>
        </div>
      </Section>
    </div>
  )
}

// -- one element -------------------------------------------------------------------------------

function ElementInspector({ editor, project, fields, el, onComputed, onUploadImage, onCreateComputed, notify }: InspectorProps & { el: TemplateElement }) {
  const update = (patch: Partial<TemplateElement>) => editor.update(el.id, patch)
  const style = (patch: Partial<TemplateElement['style']>) => editor.update(el.id, { style: patch as TemplateElement['style'] })
  const s = el.style
  const upload = useRef<HTMLInputElement>(null)
  const state = bindState(el)
  const roles: { value: ElementRole; label: ReactNode; title: string; disabled?: boolean }[] =
    el.type === 'table'
      ? [
          { value: 'static', label: 'Fixed rows', title: 'A row per line you define; cells can show fields.' },
          { value: 'repeating', label: <><Repeat /> Repeating</>, title: 'One row per related record, e.g. per subject.' },
        ]
      : [
          { value: 'static', label: 'Static', title: 'The same on every document.' },
          { value: 'variable', label: <><Variable /> Variable</>, title: 'Different for each document, from a source.' },
          ...(el.type === 'text' ? [{ value: 'computed' as ElementRole, label: <><Calculator /> Computed</>, title: 'Calculated: total, percentage, grade…' }] : []),
        ]

  function setRole(role: ElementRole) {
    if (el.type === 'table') {
      const table = el.table!
      if (role === 'repeating' && table.mode !== 'repeat') {
        update({ role, table: { ...table, mode: 'repeat', columns: table.columns.map((c) => ({ ...c, bind: c.bind ?? null })), collection: table.collection ?? { source: null, scope: 'related' } } })
      } else if (role === 'static' && table.mode !== 'fixed') {
        update({ role, table: { ...table, mode: 'fixed', rows: table.rows?.length ? table.rows : [{ id: newId('r'), cells: table.columns.map(() => ({ text: '' })) }] } })
      }
      return
    }
    if (role === 'static') {
      update({ role, bind: null, tokens: undefined })
      return
    }
    const prefix = el.role === 'static' && el.type === 'text' ? prefixFromBlank(el.text) : null
    update({
      role,
      bind: role === 'computed' && el.bind && !el.bind.startsWith('calc.') ? null : (el.bind ?? null),
      required: el.required ?? true,
      ...(prefix !== null ? { prefix, text: 'Field' } : {}),
    })
  }

  return (
    <div>
      <div className="flex items-center gap-2 border-b px-4 py-3">
        <input
          aria-label="Element name"
          value={el.name ?? ''}
          placeholder="Untitled element"
          onChange={(e) => update({ name: e.target.value })}
          className="min-w-0 flex-1 rounded-md bg-transparent px-1 py-0.5 text-sm font-medium outline-none hover:bg-muted focus:bg-muted"
        />
        <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground uppercase">{el.type}</span>
      </div>

      {el.type !== 'shape' && (
        <Section title="Behaviour">
          <Segmented label="Behaviour" value={el.type === 'table' ? (el.table?.mode === 'repeat' ? 'repeating' : 'static') : el.role} onChange={setRole} options={roles} />
          {el.type !== 'table' && (
            <p className="text-xs text-muted-foreground">
              {el.role === 'static'
                ? 'Identical on every document.'
                : el.role === 'computed'
                  ? 'Calculated from other information for each document.'
                  : 'Filled from the connected information for each document.'}
            </p>
          )}
        </Section>
      )}

      {el.type === 'text' && el.role === 'static' && (
        <Section title="Text">
          <TextField label="Text" multiline value={el.text ?? ''} onChange={(text) => update({ text })} />
        </Section>
      )}

      {el.type === 'text' && (el.role === 'variable' || el.role === 'computed') && (
        <Section
          title={el.role === 'computed' ? 'Computed field' : 'Information'}
          action={state === 'bound' ? <span className="text-[11px] font-medium text-emerald-600">Connected</span> : <span className="text-[11px] font-medium text-amber-600">Not connected</span>}
        >
          {el.tokens && Object.keys(el.tokens).length > 0 ? (
            <>
              <TextField label="Text with fields" multiline value={el.text ?? ''} onChange={(text) => update({ text })} />
              {Object.keys(el.tokens).map((token) => (
                <Row key={token} label={`{{${token}}}`}>
                  <FieldPicker label={token} value={el.tokens![token]} options={fields} onChange={(ref) => update({ tokens: { ...el.tokens, [token]: ref } })} />
                </Row>
              ))}
            </>
          ) : el.role === 'computed' ? (
            <>
              <FieldPicker label="Computed field" value={el.bind} options={fields} filter={(o) => o.groupId === 'calc'} placeholder="Choose a computed field…" onChange={(bind) => update({ bind })} />
              <div className="flex gap-1.5">
                <Button variant="outline" size="sm" onClick={() => onComputed(null, { element: el.id })}>
                  <Plus /> New
                </Button>
                {el.bind?.startsWith('calc.') && (
                  <Button variant="ghost" size="sm" onClick={() => onComputed(project.computed_fields.find((c) => `calc.${c.id}` === el.bind) ?? null)}>
                    Edit computation
                  </Button>
                )}
              </div>
            </>
          ) : (
            <FieldPicker label="Information" value={el.bind} options={fields} filter={(o) => o.kind !== 'image'} onChange={(bind, option) => update({ bind, ...(option ? { text: option.sample !== undefined && option.sample !== null ? String(option.sample) : option.label } : {}) })} />
          )}
          {!el.tokens && (
            <Row label="Before / after" hint="Fixed text shown around the value, e.g. “Roll No: ”.">
              <div className="flex gap-1.5">
                <TextField label="Prefix" value={el.prefix ?? ''} placeholder="Prefix" onChange={(prefix) => update({ prefix })} />
                <TextField label="Suffix" value={el.suffix ?? ''} placeholder="Suffix" onChange={(suffix) => update({ suffix })} />
              </div>
            </Row>
          )}
          <Row label="Format">
            <SelectField label="Format" value={el.format ?? 'auto'} onChange={(format) => update({ format })} options={FORMATS} />
          </Row>
          <Row label="Sample" hint="Shown while designing, before any data is connected.">
            <TextField label="Sample text" value={el.text ?? ''} onChange={(text) => update({ text })} />
          </Row>
          <Toggle label="Required: a document without it is incomplete" checked={el.required ?? true} onChange={(required) => update({ required })} />
        </Section>
      )}

      {el.type === 'image' && (
        <Section title="Image">
          {el.role === 'variable' ? (
            <FieldPicker label="Photo" value={el.bind} options={fields} filter={(o) => o.kind === 'image'} placeholder="Choose a photo field…" onChange={(bind) => update({ bind })} />
          ) : (
            <div className="flex flex-wrap items-center gap-1.5">
              <Button variant="outline" size="sm" onClick={() => upload.current?.click()}>
                <ImageUp /> {el.src?.asset ? 'Replace image' : 'Upload image'}
              </Button>
              {!el.src?.asset && el.src?.builtin && <span className="text-xs text-muted-foreground">Sample artwork</span>}
              <input
                ref={upload}
                type="file"
                accept="image/png,image/jpeg,image/webp"
                className="sr-only"
                onChange={async (e) => {
                  const file = e.target.files?.[0]
                  e.target.value = ''
                  if (!file) return
                  const id = await onUploadImage(file)
                  if (id) update({ src: { asset: id } })
                }}
              />
            </div>
          )}
          {el.role === 'variable' && fields.every((f) => f.kind !== 'image') && (
            <p className="text-xs text-muted-foreground">Add photographs (images or a .zip) in Data & links, then link them to your students by file name.</p>
          )}
          <Row label="Fit">
            <Segmented label="Image fit" value={el.fit ?? 'contain'} onChange={(fit) => update({ fit })} options={[{ value: 'cover', label: 'Fill' }, { value: 'contain', label: 'Fit' }]} />
          </Row>
          {el.role === 'variable' && <Toggle label="Required" checked={el.required ?? true} onChange={(required) => update({ required })} />}
        </Section>
      )}

      {el.type === 'shape' && (
        <Section title="Shape">
          <Segmented label="Shape" value={el.shape ?? 'rect'} onChange={(shape) => update({ shape })} options={[{ value: 'rect', label: 'Rectangle' }, { value: 'ellipse', label: 'Ellipse' }]} />
        </Section>
      )}

      {el.type === 'table' && el.table && (
        <TableEditor el={el} project={project} fields={fields} update={update} onComputed={onComputed} onCreateComputed={onCreateComputed} notify={notify} />
      )}

      {(el.type === 'text' || el.type === 'table') && (
        <Section title="Text style">
          <Row label="Font">
            <SelectField
              label="Font"
              value={s.fontFamily ?? 'sans'}
              onChange={(fontFamily) => style({ fontFamily, fontName: undefined })}
              options={[
                { value: 'sans', label: 'Sans (Geist)' },
                { value: 'serif', label: 'Serif (Georgia)' },
                { value: 'display', label: 'Display' },
                { value: 'mono', label: 'Monospace' },
              ]}
            />
          </Row>
          <Row label="Size">
            <NumberField label="Font size" value={s.fontSize ?? 9} onChange={(fontSize) => style({ fontSize })} suffix="pt" min={2} max={200} step={0.5} />
          </Row>
          <div className="flex flex-wrap items-center gap-1">
            <IconToggle label="Bold" active={(s.fontWeight ?? 400) >= 600} onClick={() => style({ fontWeight: (s.fontWeight ?? 400) >= 600 ? 400 : 700 })}>
              <Bold />
            </IconToggle>
            <IconToggle label="Italic" active={!!s.italic} onClick={() => style({ italic: !s.italic })}>
              <Italic />
            </IconToggle>
            <IconToggle label="Underline" active={!!s.underline} onClick={() => style({ underline: !s.underline })}>
              <Underline />
            </IconToggle>
            <IconToggle label="Upper case" active={!!s.uppercase} onClick={() => style({ uppercase: !s.uppercase })}>
              <span className="text-[10px] font-bold">AA</span>
            </IconToggle>
            <span className="mx-1 h-5 w-px bg-border" />
            {(['left', 'center', 'right'] as const).map((a) => (
              <IconToggle key={a} label={`Align ${a}`} active={(s.align ?? 'left') === a} onClick={() => style({ align: a })}>
                {a === 'left' ? <AlignLeft /> : a === 'center' ? <AlignCenter /> : <AlignRight />}
              </IconToggle>
            ))}
            <span className="mx-1 h-5 w-px bg-border" />
            {(['top', 'middle', 'bottom'] as const).map((v) => (
              <IconToggle key={v} label={`Vertical ${v}`} active={(s.valign ?? 'middle') === v} onClick={() => style({ valign: v })}>
                {v === 'top' ? <ArrowUpToLine /> : v === 'middle' ? <span className="text-[10px] font-bold">≡</span> : <ArrowDownToLine />}
              </IconToggle>
            ))}
          </div>
          <Row label="Colour">
            <ColorField label="Text colour" value={s.color} onChange={(color) => style({ color })} />
          </Row>
          <Swatches onPick={(color) => style({ color })} />
          <Row label="Line height">
            <NumberField label="Line height" value={s.lineHeight ?? 1.2} onChange={(lineHeight) => style({ lineHeight })} step={0.05} min={0.6} max={4} />
          </Row>
          <Row label="Spacing">
            <NumberField label="Letter spacing" value={s.letterSpacing ?? 0} onChange={(letterSpacing) => style({ letterSpacing })} step={0.1} suffix="pt" />
          </Row>
          {el.type === 'table' && (
            <>
              <Row label="Header fill">
                <ColorField label="Header background" value={s.headerBackground} onChange={(headerBackground) => style({ headerBackground })} />
              </Row>
              <Row label="Header text">
                <ColorField label="Header text colour" value={s.headerColor} onChange={(headerColor) => style({ headerColor })} />
              </Row>
              <Row label="Stripes">
                <ColorField label="Stripe colour" allowNone value={s.stripe} onChange={(stripe) => style({ stripe })} />
              </Row>
            </>
          )}
        </Section>
      )}

      <Section title="Fill & border">
        <Row label="Fill">
          <ColorField label="Fill" allowNone value={s.background} onChange={(background) => style({ background })} />
        </Row>
        <Row label="Border">
          <div className="flex items-center gap-1.5">
            <NumberField label="Border width" value={s.borderWidth ?? 0} onChange={(borderWidth) => style({ borderWidth })} step={0.1} min={0} suffix="mm" />
            <ColorField label="Border colour" value={s.borderColor} onChange={(borderColor) => style({ borderColor })} />
          </div>
        </Row>
        <Row label="Corners">
          <NumberField label="Corner radius" value={s.borderRadius ?? 0} onChange={(borderRadius) => style({ borderRadius })} step={0.5} min={0} suffix="mm" />
        </Row>
        {el.type === 'text' && (
          <Row label="Padding">
            <NumberField label="Padding" value={s.padding ?? 0} onChange={(padding) => style({ padding })} step={0.5} min={0} suffix="mm" />
          </Row>
        )}
        <Row label="Opacity">
          <NumberField label="Opacity" value={Math.round((s.opacity ?? 1) * 100)} onChange={(v) => style({ opacity: Math.max(0, Math.min(1, v / 100)) })} step={5} min={0} max={100} suffix="%" />
        </Row>
      </Section>

      <Section title="Position">
        <div className="grid grid-cols-2 gap-1.5">
          <Labeled label="X">
            <NumberField label="X" value={el.x} onChange={(x) => update({ x })} suffix="mm" />
          </Labeled>
          <Labeled label="Y">
            <NumberField label="Y" value={el.y} onChange={(y) => update({ y })} suffix="mm" />
          </Labeled>
          <Labeled label="W">
            <NumberField label="Width" value={el.w} onChange={(w) => update({ w: Math.max(0.2, w) })} suffix="mm" />
          </Labeled>
          <Labeled label="H">
            <NumberField label="Height" value={el.h} onChange={(h) => update({ h: Math.max(0.2, h) })} suffix="mm" />
          </Labeled>
          <Labeled label="Rotate">
            <NumberField label="Rotation" value={el.rotation ?? 0} onChange={(rotation) => update({ rotation })} step={1} suffix="°" />
          </Labeled>
        </div>
        <div className="flex flex-wrap gap-1">
          <IconToggle label="Bring to front" onClick={() => editor.reorder(el.id, 'front')}>
            <ChevronsUp />
          </IconToggle>
          <IconToggle label="Send to back" onClick={() => editor.reorder(el.id, 'back')}>
            <ChevronsDown />
          </IconToggle>
          <IconToggle label={el.locked ? 'Unlock' : 'Lock'} active={!!el.locked} onClick={() => update({ locked: !el.locked })}>
            {el.locked ? <Lock /> : <Unlock />}
          </IconToggle>
          <IconToggle label={el.hidden ? 'Show' : 'Hide'} active={!!el.hidden} onClick={() => update({ hidden: !el.hidden })}>
            {el.hidden ? <EyeOff /> : <Eye />}
          </IconToggle>
          <IconToggle label="Duplicate" onClick={() => editor.duplicate([el.id])}>
            <Copy />
          </IconToggle>
          <IconToggle label="Delete" danger onClick={() => editor.remove([el.id])}>
            <Trash2 />
          </IconToggle>
        </div>
      </Section>
    </div>
  )
}

function Labeled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="w-9 shrink-0 text-[11px] text-muted-foreground">{label}</span>
      {children}
    </div>
  )
}

function IconToggle({ label, active, onClick, children, danger }: { label: string; active?: boolean; onClick: () => void; children: ReactNode; danger?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        'flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground [&_svg]:size-3.5',
        active && 'bg-primary/10 text-primary',
        danger && 'hover:bg-destructive/10 hover:text-destructive',
      )}
    >
      {children}
    </button>
  )
}

// -- tables ---------------------------------------------------------------------------------

function TableEditor({
  el,
  project,
  fields,
  update,
  onComputed,
  onCreateComputed,
  notify,
}: {
  el: TemplateElement
  project: Project
  fields: FieldOption[]
  update: (patch: Partial<TemplateElement>) => void
  onComputed: InspectorProps['onComputed']
  onCreateComputed: InspectorProps['onCreateComputed']
  notify: (m: string) => void
}) {
  const table = el.table!
  const setTable = (patch: Partial<NonNullable<TemplateElement['table']>>) => update({ table: { ...table, ...patch } })
  const columns = table.columns

  if (table.mode === 'repeat') {
    const sourceId = table.collection?.source ? String(table.collection.source) : ''
    const source = project.sources.find((s) => String(s.id) === sourceId)
    const sourceFields = fields.filter((f) => f.groupId === sourceId)
    return (
      <Section title="Rows">
        <Row label="One row per">
          <SelectField
            label="Row source"
            value={sourceId}
            onChange={(v) => setTable({ collection: { scope: table.collection?.scope ?? 'related', source: v || null }, columns: columns.map((c) => ({ ...c, bind: null })) })}
            options={[{ value: '', label: 'Choose a source…' }, ...project.sources.filter((s) => s.status === 'ready').map((s) => ({ value: String(s.id), label: `record of ${s.name}` }))]}
          />
        </Row>
        <Row label="Which rows">
          <Segmented
            label="Which rows"
            value={table.collection?.scope ?? 'related'}
            onChange={(scope) => setTable({ collection: { source: table.collection?.source ?? null, ...table.collection, scope } })}
            options={[
              { value: 'related', label: 'Linked to each', title: 'Only the records linked to each document (e.g. that student’s marks).' },
              { value: 'all', label: 'All rows', title: 'Every row on every document (e.g. the exam timetable).' },
            ]}
          />
        </Row>
        {source && table.collection?.scope !== 'all' && !fields.some((f) => f.groupId === sourceId && f.collection) && (
          <p className="rounded-md bg-amber-50 px-2 py-1.5 text-xs text-amber-800">
            Link {source.name} to the primary source with “many records per document” in Data & links.
          </p>
        )}
        <div className="grid gap-1.5">
          <span className="text-xs text-muted-foreground">Columns</span>
          {columns.map((col, i) => (
            <div key={col.id} className="grid grid-cols-[1fr_1fr_auto] items-center gap-1">
              <TextField label="Column heading" value={col.header} onChange={(header) => setTable({ columns: columns.map((c, j) => (j === i ? { ...c, header } : c)) })} />
              <SelectField
                label="Column field"
                value={col.bind ?? ''}
                onChange={(bind) => setTable({ columns: columns.map((c, j) => (j === i ? { ...c, bind: bind || null } : c)) })}
                options={[{ value: '', label: '—' }, ...sourceFields.map((f) => ({ value: f.ref.split('.').slice(1).join('.'), label: f.label }))]}
              />
              <button type="button" aria-label="Remove column" onClick={() => setTable({ columns: columns.filter((_, j) => j !== i) })} className="rounded p-1 text-muted-foreground hover:bg-muted">
                <X className="size-3.5" />
              </button>
            </div>
          ))}
          <Button variant="outline" size="sm" className="w-max" onClick={() => setTable({ columns: [...columns, { id: newId('c'), header: 'Column', width: 1, bind: null }] })}>
            <Plus /> Column
          </Button>
        </div>
        <ColumnWidths columns={columns} onChange={(cols) => setTable({ columns: cols })} />
      </Section>
    )
  }

  const rows = table.rows ?? []
  function setCell(r: number, c: number, patch: Partial<{ text: string; bind: string | null; variable: boolean }>) {
    setTable({ rows: rows.map((row, i) => (i !== r ? row : { ...row, cells: row.cells.map((cell, j) => (j === c ? { ...cell, ...patch } : cell)) })) })
  }

  // Result helper: per-subject grades, then total, percentage, grade and result.
  async function createSummary() {
    const obtainedCol = columns.findIndex((c) => /obtain|marks|score/i.test(c.header) && !/max/i.test(c.header))
    const maxCol = columns.findIndex((c) => /max/i.test(c.header))
    const gradeCol = columns.findIndex((c) => /grade/i.test(c.header))
    if (obtainedCol < 0) {
      notify('Name a column “Marks obtained” so the marks can be found.')
      return
    }
    const marked = rows.map((row) => ({ row, ref: row.cells[obtainedCol]?.bind, max: Number(row.cells[maxCol]?.text) || 100 }))
    const bound = marked.filter((m) => m.ref)
    if (!bound.length) {
      notify('Connect the marks cells first: choose each subject’s marks in the table rows.')
      return
    }
    const created: ComputedField[] = []
    const newRows = rows.map((row) => ({ ...row, cells: [...row.cells] }))
    if (gradeCol >= 0) {
      newRows.forEach((row) => {
        const m = marked.find((x) => x.row.id === row.id)
        if (!m?.ref) return
        const id = newId('g')
        created.push({ id, label: `${row.cells[0]?.text || 'Subject'} grade`, op: 'grade', inputs: [m.ref], params: { max: m.max } })
        row.cells[gradeCol] = { ...row.cells[gradeCol], bind: `calc.${id}`, variable: true }
      })
    }
    const totalMax = bound.reduce((sum, m) => sum + m.max, 0)
    const total = newId('total')
    const pct = newId('pct')
    created.push(
      { id: total, label: 'Total marks', op: 'sum', inputs: bound.map((m) => m.ref!), params: {} },
      { id: pct, label: 'Percentage', op: 'percent', inputs: [`calc.${total}`], params: { max: totalMax, decimals: 2 } },
      { id: newId('grade'), label: 'Overall grade', op: 'grade', inputs: [`calc.${pct}`], params: {} },
      { id: newId('result'), label: 'Result', op: 'result', inputs: bound.map((m) => m.ref!), params: { max: bound[0]?.max ?? 100 } },
    )
    setTable({ rows: newRows })
    await onCreateComputed(created)
    notify('Created subject grades, Total marks, Percentage, Overall grade and Result. Connect them to the summary boxes.')
  }

  return (
    <Section title="Table" action={<Button variant="ghost" size="xs" onClick={() => setTable({ columns: [...columns, { id: newId('c'), header: 'Column', width: 1 }], rows: rows.map((r) => ({ ...r, cells: [...r.cells, { text: '' }] })) })}><Plus /> Column</Button>}>
      <div className="grid gap-1">
        <div className="grid gap-1" style={{ gridTemplateColumns: `repeat(${columns.length}, minmax(0,1fr)) 20px` }}>
          {columns.map((col, i) => (
            <div key={col.id} className="group flex min-w-0 items-center gap-0.5">
              <div className="min-w-0 flex-1">
                <TextField label="Column heading" value={col.header} onChange={(header) => setTable({ columns: columns.map((c, j) => (j === i ? { ...c, header } : c)) })} />
              </div>
              {columns.length > 1 && (
                <button
                  type="button"
                  title="Remove column"
                  aria-label={`Remove column ${col.header || i + 1}`}
                  onClick={() =>
                    setTable({
                      columns: columns.filter((_, j) => j !== i),
                      rows: rows.map((r) => ({ ...r, cells: r.cells.filter((_, j) => j !== i) })),
                    })
                  }
                  className="shrink-0 rounded p-0.5 text-muted-foreground opacity-40 transition-opacity hover:bg-muted hover:text-destructive group-hover:opacity-100 focus-visible:opacity-100"
                >
                  <X className="size-3" />
                </button>
              )}
            </div>
          ))}
          <span />
          {rows.map((row, r) => (
            <RowCells key={row.id} row={row} r={r} columns={columns.length} fields={fields} setCell={setCell} remove={() => setTable({ rows: rows.filter((_, i) => i !== r) })} />
          ))}
        </div>
        <p className="text-[11px] text-muted-foreground">Click ◇ in a cell to fill it from a field, or ◆ to switch back to plain text.</p>
        <div className="flex flex-wrap gap-1.5">
          <Button variant="outline" size="sm" onClick={() => setTable({ rows: [...rows, { id: newId('r'), cells: columns.map(() => ({ text: '' })) }] })}>
            <Plus /> Row
          </Button>
          {project.kind === 'result' && (
            <Button variant="secondary" size="sm" onClick={createSummary}>
              <Sparkles /> Grades & totals
            </Button>
          )}
          {columns.length > 0 && rows.length > 0 && (
            <Button variant="ghost" size="sm" onClick={() => onComputed(null, { element: el.id })}>
              <Calculator /> Computed field
            </Button>
          )}
        </div>
        <ColumnWidths columns={columns} onChange={(cols) => setTable({ columns: cols })} />
      </div>
    </Section>
  )
}

function RowCells({
  row,
  r,
  columns,
  fields,
  setCell,
  remove,
}: {
  row: NonNullable<NonNullable<TemplateElement['table']>['rows']>[number]
  r: number
  columns: number
  fields: FieldOption[]
  setCell: (r: number, c: number, patch: Partial<{ text: string; bind: string | null; variable: boolean }>) => void
  remove: () => void
}) {
  return (
    <>
      {Array.from({ length: columns }, (_, c) => {
        const cell = row.cells[c] ?? { text: '' }
        const isField = Boolean(cell.bind || cell.variable)
        return (
          <div key={c} className="flex min-w-0 items-center gap-0.5">
            {isField ? (
              <>
                <div className="min-w-0 flex-1">
                  <FieldPicker label={`Row ${r + 1} column ${c + 1}`} value={cell.bind} options={fields} filter={(o) => o.kind !== 'image'} placeholder="Field…" onChange={(bind) => setCell(r, c, bind ? { bind, variable: true } : { bind: null, variable: false, text: '' })} />
                </div>
                <button
                  type="button"
                  title="Switch to plain text"
                  aria-label="Switch to plain text"
                  onClick={() => setCell(r, c, { bind: null, variable: false })}
                  className="shrink-0 rounded px-0.5 text-xs text-violet-600 hover:bg-violet-50"
                >
                  ◆
                </button>
              </>
            ) : (
              <>
                <div className="min-w-0 flex-1">
                  <TextField label={`Row ${r + 1} column ${c + 1}`} value={cell.text ?? ''} onChange={(text) => setCell(r, c, { text })} />
                </div>
                <button
                  type="button"
                  title="Fill from a field"
                  aria-label="Fill from a field"
                  onClick={() => setCell(r, c, { variable: true })}
                  className="shrink-0 rounded px-0.5 text-xs text-violet-500 hover:bg-violet-50"
                >
                  ◇
                </button>
              </>
            )}
          </div>
        )
      })}
      <button type="button" aria-label={`Remove row ${r + 1}`} onClick={remove} className="flex items-center justify-center rounded text-muted-foreground hover:bg-muted">
        <X className="size-3" />
      </button>
    </>
  )
}

function ColumnWidths({ columns, onChange }: { columns: NonNullable<TemplateElement['table']>['columns']; onChange: (c: NonNullable<TemplateElement['table']>['columns']) => void }) {
  return (
    <details className="text-xs">
      <summary className="cursor-pointer text-muted-foreground">Column widths and alignment</summary>
      <div className="mt-2 grid gap-1.5">
        {columns.map((col, i) => (
          <div key={col.id} className="grid grid-cols-[1fr_70px_96px] items-center gap-1.5">
            <span className="truncate">{col.header || `Column ${i + 1}`}</span>
            <NumberField label="Relative width" value={col.width ?? 1} step={0.1} min={0.1} onChange={(width) => onChange(columns.map((c, j) => (j === i ? { ...c, width } : c)))} />
            <SelectField label="Alignment" value={col.align ?? 'left'} onChange={(align) => onChange(columns.map((c, j) => (j === i ? { ...c, align } : c)))} options={[{ value: 'left', label: 'Left' }, { value: 'center', label: 'Centre' }, { value: 'right', label: 'Right' }]} />
          </div>
        ))}
      </div>
    </details>
  )
}
