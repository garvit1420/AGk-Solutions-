import { useState } from 'react'
import type { ReactNode } from 'react'
import {
  Calculator,
  Circle,
  Database,
  Eye,
  EyeOff,
  FileUp,
  GripVertical,
  Heading,
  Image,
  Layers,
  LayoutTemplate,
  Lock,
  Minus,
  Plus,
  Search,
  Shapes,
  Square,
  Table,
  Table2,
  TextCursorInput,
  Type,
  UserSquare2,
} from 'lucide-react'

import { cn } from '@/lib/utils'

import { allElements } from '../render/sides'
import type { FieldOption } from '../fields'
import { bindState, sampleText } from '../fields'
import type { ComputedField, Project } from '../types'
import { FIELD_MIME } from './Canvas'
import { makeField, makeImage, makePhoto, makeShape, makeTable, makeText } from './elements'
import type { Editor } from './useEditor'

type Tab = 'insert' | 'fields' | 'layers'

export function LeftPanel({
  editor,
  project,
  fields,
  onImport,
  onTemplates,
  onData,
  onComputed,
}: {
  editor: Editor
  project: Project
  fields: FieldOption[]
  onImport: () => void
  onTemplates: () => void
  onData: () => void
  onComputed: (field: ComputedField | null) => void
}) {
  const [tab, setTab] = useState<Tab>(project.sources.length ? 'fields' : 'insert')
  return (
    <div className="flex h-full flex-col">
      <div className="grid grid-cols-3 gap-1 border-b p-2" role="tablist">
        {(
          [
            ['insert', 'Insert', Plus],
            ['fields', 'Fields', Database],
            ['layers', 'Layers', Layers],
          ] as const
        ).map(([value, label, Icon]) => (
          <button
            key={value}
            role="tab"
            aria-selected={tab === value}
            onClick={() => setTab(value)}
            className={cn(
              'flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-medium transition-colors',
              tab === value ? 'bg-primary/10 text-primary' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
            )}
          >
            <Icon className="size-3.5" /> {label}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === 'insert' && <InsertTab editor={editor} onImport={onImport} onTemplates={onTemplates} />}
        {tab === 'fields' && <FieldsTab editor={editor} project={project} fields={fields} onData={onData} onComputed={onComputed} />}
        {tab === 'layers' && <LayersTab editor={editor} />}
      </div>
    </div>
  )
}

function Tile({ icon, label, onClick, hint }: { icon: ReactNode; label: string; onClick: () => void; hint?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={hint}
      className="flex flex-col items-center gap-1.5 rounded-xl border bg-background px-2 py-3 text-xs font-medium transition-all hover:-translate-y-0.5 hover:border-primary/30 hover:shadow-sm [&_svg]:size-5 [&_svg]:text-primary"
    >
      {icon}
      {label}
    </button>
  )
}

function InsertTab({ editor, onImport, onTemplates }: { editor: Editor; onImport: () => void; onTemplates: () => void }) {
  const t = editor.template
  return (
    <div className="grid gap-5 p-3">
      <div>
        <h3 className="mb-2 px-1 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Text</h3>
        <div className="grid grid-cols-3 gap-2">
          <Tile icon={<Heading />} label="Heading" onClick={() => editor.add([makeText(t, 'heading')])} />
          <Tile icon={<Type />} label="Text" onClick={() => editor.add([makeText(t)])} />
          <Tile icon={<TextCursorInput />} label="Field" hint="Text filled from your information" onClick={() => editor.add([makeField(t, null)])} />
        </div>
      </div>
      <div>
        <h3 className="mb-2 px-1 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Images</h3>
        <div className="grid grid-cols-3 gap-2">
          <Tile icon={<Image />} label="Image" hint="Logo, signature or decoration: the same on every document" onClick={() => editor.add([makeImage(t)])} />
          <Tile icon={<UserSquare2 />} label="Photo" hint="A different photograph on every document" onClick={() => editor.add([makePhoto(t)])} />
        </div>
      </div>
      <div>
        <h3 className="mb-2 px-1 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Shapes</h3>
        <div className="grid grid-cols-3 gap-2">
          <Tile icon={<Square />} label="Box" onClick={() => editor.add([makeShape(t, 'rect')])} />
          <Tile icon={<Circle />} label="Ellipse" onClick={() => editor.add([makeShape(t, 'ellipse')])} />
          <Tile icon={<Minus />} label="Line" onClick={() => editor.add([makeShape(t, 'line')])} />
        </div>
      </div>
      <div>
        <h3 className="mb-2 px-1 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Tables</h3>
        <div className="grid grid-cols-3 gap-2">
          <Tile icon={<Table />} label="Table" hint="Rows you define; cells can show fields" onClick={() => editor.add([makeTable(t, 'fixed')])} />
          <Tile icon={<Table2 />} label="Repeating" hint="One row per related record, e.g. each subject or exam" onClick={() => editor.add([makeTable(t, 'repeat')])} />
        </div>
      </div>
      <div className="grid gap-2 rounded-xl border border-dashed bg-muted/30 p-3">
        <h3 className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Design</h3>
        <button type="button" onClick={onTemplates} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-background">
          <LayoutTemplate className="size-4 text-primary" /> Change template
        </button>
        <button type="button" onClick={onImport} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-background">
          <FileUp className="size-4 text-primary" /> Import Word or PDF
        </button>
      </div>
    </div>
  )
}

function FieldsTab({ editor, project, fields, onData, onComputed }: { editor: Editor; project: Project; fields: FieldOption[]; onData: () => void; onComputed: (f: ComputedField | null) => void }) {
  const [query, setQuery] = useState('')
  const used = new Map<string, number>()
  for (const el of allElements(editor.full)) {
    const refs = [el.bind, ...Object.values(el.tokens ?? {}), ...(el.table?.rows ?? []).flatMap((r) => r.cells.map((c) => c.bind))]
    for (const ref of refs) if (ref) used.set(ref, (used.get(ref) ?? 0) + 1)
  }
  const q = query.trim().toLowerCase()
  const list = fields.filter((f) => !q || `${f.group} ${f.label}`.toLowerCase().includes(q))
  const groups = new Map<string, FieldOption[]>()
  for (const f of list) groups.set(f.groupId, [...(groups.get(f.groupId) ?? []), f])
  const unboundCount = allElements(editor.full).filter((e) => bindState(e) === 'unbound' && e.required !== false).length

  if (!project.sources.length) {
    return (
      <div className="flex flex-col items-center px-5 py-10 text-center">
        <div className="flex size-12 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-100 to-violet-100">
          <Database className="size-6 text-primary" />
        </div>
        <p className="mt-3 text-sm font-medium">No information yet</p>
        <p className="mt-1 text-xs text-muted-foreground">Upload Excel or CSV files, photographs, or use the school’s own records. Their columns appear here to drag onto the design.</p>
        <button type="button" onClick={onData} className="mt-4 rounded-full bg-primary px-4 py-1.5 text-sm font-medium text-primary-foreground hover:bg-primary/90">
          Add information
        </button>
      </div>
    )
  }
  return (
    <div className="grid gap-3 p-3">
      {unboundCount > 0 && (
        <p className="rounded-lg bg-amber-50 px-2.5 py-2 text-xs text-amber-900">
          {unboundCount} field{unboundCount === 1 ? '' : 's'} on the design still need information. Drag a field onto {unboundCount === 1 ? 'it' : 'them'}.
        </p>
      )}
      <label className="relative">
        <span className="sr-only">Search fields</span>
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search fields" className="h-8 w-full rounded-lg border bg-background pr-2 pl-8 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring/40" />
      </label>
      {[...groups.entries()].map(([groupId, items]) => {
        const head = items[0]
        if (!head) return null
        const source = project.sources.find((s) => String(s.id) === groupId)
        return (
          <div key={groupId}>
            <div className="mb-1 flex items-center gap-1.5 px-1">
              {groupId === 'calc' ? <Calculator className="size-3.5 text-violet-500" /> : groupId === 'sys' ? <Shapes className="size-3.5 text-slate-500" /> : <Database className="size-3.5 text-indigo-500" />}
              <span className="min-w-0 flex-1 truncate text-xs font-semibold">{head.group}</span>
              {source && source.id === project.primary_source && <span className="rounded-full bg-primary/10 px-1.5 text-[10px] font-medium text-primary">primary</span>}
              {head.unreachable && <span className="rounded-full bg-amber-100 px-1.5 text-[10px] font-medium text-amber-800">not linked</span>}
              {head.collection && <span className="rounded-full bg-sky-100 px-1.5 text-[10px] font-medium text-sky-800">many</span>}
            </div>
            <ul className="grid gap-1">
              {items.map((f) => (
                <li key={f.ref}>
                  <div
                    draggable
                    onDragStart={(e) => {
                      e.dataTransfer.setData(FIELD_MIME, JSON.stringify(f))
                      e.dataTransfer.setData('text/plain', f.label)
                      e.dataTransfer.effectAllowed = 'copy'
                    }}
                    onClick={() => groupId === 'calc' && onComputed(project.computed_fields.find((c) => `calc.${c.id}` === f.ref) ?? null)}
                    title={groupId === 'calc' ? 'Drag onto the design, or click to edit' : 'Drag onto the design'}
                    className={cn(
                      'group flex cursor-grab items-center gap-1.5 rounded-lg border bg-background px-2 py-1.5 text-xs transition-colors hover:border-primary/40 hover:bg-primary/5 active:cursor-grabbing',
                      f.unreachable && 'opacity-60',
                    )}
                  >
                    <GripVertical className="size-3 shrink-0 text-muted-foreground/50 group-hover:text-primary" />
                    <span className="min-w-0 flex-1 truncate font-medium">{f.label}</span>
                    {f.kind === 'image' ? (
                      <Image className="size-3.5 text-muted-foreground" />
                    ) : (
                      f.sample !== undefined && f.sample !== null && <span className="max-w-20 truncate text-muted-foreground">{sampleText(f.sample)}</span>
                    )}
                    {used.get(f.ref) ? <span className="rounded bg-violet-100 px-1 text-[10px] font-semibold text-violet-700">{used.get(f.ref)}</span> : null}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )
      })}
      <div className="flex flex-wrap gap-1.5 border-t pt-3">
        <button type="button" onClick={() => onComputed(null)} className="flex items-center gap-1.5 rounded-lg border border-dashed px-2.5 py-1.5 text-xs font-medium text-violet-700 hover:bg-violet-50">
          <Calculator className="size-3.5" /> New computed field
        </button>
        <button type="button" onClick={onData} className="flex items-center gap-1.5 rounded-lg border border-dashed px-2.5 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-50">
          <Database className="size-3.5" /> Add or link data
        </button>
      </div>
    </div>
  )
}

function LayersTab({ editor }: { editor: Editor }) {
  const items = [...editor.template.elements].reverse()
  return (
    <ul className="grid gap-0.5 p-2">
      {items.length === 0 && <li className="p-4 text-center text-xs text-muted-foreground">The page is empty.</li>}
      {items.map((el) => {
        const state = bindState(el)
        const selected = editor.selection.includes(el.id)
        return (
          <li key={el.id}>
            <div
              role="button"
              tabIndex={0}
              onClick={(e) => editor.select(e.shiftKey ? [...editor.selection, el.id] : [el.id])}
              onKeyDown={(e) => e.key === 'Enter' && editor.select([el.id])}
              className={cn('group flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs', selected ? 'bg-primary/10 text-primary' : 'hover:bg-muted')}
            >
              <span
                className={cn(
                  'size-2 shrink-0 rounded-full',
                  state === 'static' ? 'bg-slate-300' : state === 'bound' ? 'bg-violet-500' : 'bg-amber-500',
                )}
                title={state === 'static' ? 'Static' : state === 'bound' ? 'Connected' : 'Not connected'}
              />
              <span className={cn('min-w-0 flex-1 truncate', el.hidden && 'opacity-50')}>{el.name || el.text || el.type}</span>
              {el.locked && <Lock className="size-3 text-muted-foreground" />}
              <button
                type="button"
                aria-label={el.hidden ? 'Show' : 'Hide'}
                onClick={(e) => {
                  e.stopPropagation()
                  editor.update(el.id, { hidden: !el.hidden })
                }}
                className="rounded p-0.5 text-muted-foreground opacity-0 group-hover:opacity-100 hover:bg-background"
              >
                {el.hidden ? <EyeOff className="size-3" /> : <Eye className="size-3" />}
              </button>
            </div>
          </li>
        )
      })}
    </ul>
  )
}
