import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { CSSProperties, PointerEvent as ReactPointerEvent } from 'react'
import { Lock, Maximize, Minus, Plus, Type } from 'lucide-react'

import { cn } from '@/lib/utils'

import type { FieldOption } from '../fields'
import { bindState, refLabel } from '../fields'
import { DocumentPage, MM_TO_PX, textStyle } from '../render/DocumentPage'
import type { Project, ResolvedElementValue, TemplateElement } from '../types'
import { bindPatch, makeField } from './elements'
import type { Editor } from './useEditor'
import { newId } from './useEditor'

export const FIELD_MIME = 'application/x-studio-field'

type Handle = 'n' | 's' | 'e' | 'w' | 'ne' | 'nw' | 'se' | 'sw'
const HANDLES: Handle[] = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w']

interface Gesture {
  kind: 'move' | 'resize'
  handle?: Handle
  startX: number
  startY: number
  originals: { id: string; x: number; y: number; w: number; h: number }[]
  moved: boolean
}

interface CanvasProps {
  editor: Editor
  project: Project
  showMarkers: boolean
  showDetected: boolean
  preview?: Record<string, ResolvedElementValue> | null
  notify: (message: string) => void
}

export function Canvas({ editor, project, showMarkers, showDetected, preview, notify }: CanvasProps) {
  const { template, selection } = editor
  const viewport = useRef<HTMLDivElement>(null)
  const pageBox = useRef<HTMLDivElement>(null)
  const [zoom, setZoom] = useState(1)
  const [fitted, setFitted] = useState(false)
  const [guides, setGuides] = useState<{ x: number[]; y: number[] }>({ x: [], y: [] })
  const [editing, setEditing] = useState<string | null>(null)
  const gesture = useRef<Gesture | null>(null)
  const scale = MM_TO_PX * zoom

  const fit = useCallback(() => {
    const box = viewport.current
    if (!box) return
    const availW = box.clientWidth - 96
    const availH = box.clientHeight - 96
    const z = Math.min(availW / (template.page.width * MM_TO_PX), availH / (template.page.height * MM_TO_PX))
    setZoom(Math.max(0.2, Math.min(6, Math.round(z * 100) / 100)))
  }, [template.page.width, template.page.height])

  useLayoutEffect(() => {
    fit()
    setFitted(true)
  }, [fit])

  useEffect(() => {
    const box = viewport.current
    if (!box) return
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return
      e.preventDefault()
      setZoom((z) => Math.max(0.2, Math.min(6, z * (e.deltaY < 0 ? 1.1 : 0.9))))
    }
    box.addEventListener('wheel', onWheel, { passive: false })
    return () => box.removeEventListener('wheel', onWheel)
  }, [])

  const toMm = useCallback(
    (clientX: number, clientY: number) => {
      const rect = pageBox.current!.getBoundingClientRect()
      return { x: (clientX - rect.left) / scale, y: (clientY - rect.top) / scale }
    },
    [scale],
  )

  // -- dragging and resizing ------------------------------------------------------

  const snapLines = useCallback(
    (moving: Set<string>) => {
      const xs = [0, template.page.width / 2, template.page.width]
      const ys = [0, template.page.height / 2, template.page.height]
      for (const el of template.elements) {
        if (moving.has(el.id) || el.hidden) continue
        xs.push(el.x, el.x + el.w / 2, el.x + el.w)
        ys.push(el.y, el.y + el.h / 2, el.y + el.h)
      }
      return { xs, ys }
    },
    [template],
  )

  function nearest(values: number[], lines: number[], threshold: number) {
    let best: { delta: number; line: number } | null = null
    for (const v of values) {
      for (const line of lines) {
        const delta = line - v
        if (Math.abs(delta) <= threshold && (!best || Math.abs(delta) < Math.abs(best.delta))) best = { delta, line }
      }
    }
    return best
  }

  useEffect(() => {
    function onMove(e: PointerEvent) {
      const g = gesture.current
      if (!g) return
      const p = toMm(e.clientX, e.clientY)
      let dx = p.x - g.startX
      let dy = p.y - g.startY
      if (!g.moved) {
        if (Math.hypot(dx, dy) * scale < 3) return
        editor.begin()
        g.moved = true
      }
      const threshold = 6 / scale
      const moving = new Set(g.originals.map((o) => o.id))
      const { xs, ys } = e.altKey ? { xs: [], ys: [] } : snapLines(moving)
      const shown: { x: number[]; y: number[] } = { x: [], y: [] }
      if (g.kind === 'move') {
        const left = Math.min(...g.originals.map((o) => o.x)) + dx
        const top = Math.min(...g.originals.map((o) => o.y)) + dy
        const right = Math.max(...g.originals.map((o) => o.x + o.w)) + dx
        const bottom = Math.max(...g.originals.map((o) => o.y + o.h)) + dy
        const sx = nearest([left, (left + right) / 2, right], xs, threshold)
        const sy = nearest([top, (top + bottom) / 2, bottom], ys, threshold)
        if (sx) {
          dx += sx.delta
          shown.x.push(sx.line)
        }
        if (sy) {
          dy += sy.delta
          shown.y.push(sy.line)
        }
        const byId = new Map(g.originals.map((o) => [o.id, o]))
        editor.update(
          [...moving],
          (el) => {
            const o = byId.get(el.id)
            return o ? { x: round(o.x + dx), y: round(o.y + dy) } : {}
          },
          { transient: true },
        )
      } else {
        const o = g.originals[0]
        const h = g.handle
        if (!o || !h) return
        let x1 = o.x
        let y1 = o.y
        let x2 = o.x + o.w
        let y2 = o.y + o.h
        if (h.includes('w')) x1 += dx
        if (h.includes('e')) x2 += dx
        if (h.includes('n')) y1 += dy
        if (h.includes('s')) y2 += dy
        const snapX = nearest(h.includes('w') ? [x1] : h.includes('e') ? [x2] : [], xs, threshold)
        const snapY = nearest(h.includes('n') ? [y1] : h.includes('s') ? [y2] : [], ys, threshold)
        if (snapX) {
          if (h.includes('w')) x1 += snapX.delta
          else x2 += snapX.delta
          shown.x.push(snapX.line)
        }
        if (snapY) {
          if (h.includes('n')) y1 += snapY.delta
          else y2 += snapY.delta
          shown.y.push(snapY.line)
        }
        if (e.shiftKey && h.length === 2) {
          const ratio = o.w / o.h
          const w = Math.abs(x2 - x1)
          if (h.includes('n')) y1 = y2 - w / ratio
          else y2 = y1 + w / ratio
        }
        const min = 1
        const nx = Math.min(x1, x2 - min)
        const ny = Math.min(y1, y2 - min)
        editor.update(o.id, { x: round(nx), y: round(ny), w: round(Math.max(min, x2 - nx)), h: round(Math.max(min, y2 - ny)) }, { transient: true })
      }
      setGuides(shown)
    }
    function onUp() {
      gesture.current = null
      setGuides({ x: [], y: [] })
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
  }, [editor, scale, snapLines, toMm])

  function startMove(el: TemplateElement, e: ReactPointerEvent) {
    if (e.button !== 0 || editing === el.id) return
    e.stopPropagation()
    let ids: string[]
    if (e.shiftKey || e.metaKey || e.ctrlKey) {
      ids = selection.includes(el.id) ? selection.filter((id) => id !== el.id) : [...selection, el.id]
    } else {
      ids = selection.includes(el.id) ? selection : [el.id]
    }
    editor.select(ids)
    const movable = template.elements.filter((x) => ids.includes(x.id) && !x.locked)
    if (!movable.length) return
    const p = toMm(e.clientX, e.clientY)
    gesture.current = {
      kind: 'move',
      startX: p.x,
      startY: p.y,
      originals: movable.map(({ id, x, y, w, h }) => ({ id, x, y, w, h })),
      moved: false,
    }
  }

  function startResize(el: TemplateElement, handle: Handle, e: ReactPointerEvent) {
    e.stopPropagation()
    const p = toMm(e.clientX, e.clientY)
    gesture.current = { kind: 'resize', handle, startX: p.x, startY: p.y, originals: [{ id: el.id, x: el.x, y: el.y, w: el.w, h: el.h }], moved: false }
  }

  // -- dropping fields ------------------------------------------------------------

  function readField(e: React.DragEvent): FieldOption | null {
    const raw = e.dataTransfer.getData(FIELD_MIME)
    if (!raw) return null
    try {
      return JSON.parse(raw) as FieldOption
    } catch {
      return null
    }
  }

  function dropOnElement(el: TemplateElement, e: React.DragEvent) {
    const field = readField(e)
    if (!field) return
    e.preventDefault()
    e.stopPropagation()
    if (el.type === 'table' && el.table?.mode === 'repeat') {
      const [sourceId, column] = field.ref.split('.')
      const current = el.table.collection?.source
      if (current && String(current) !== sourceId) {
        notify('This table’s rows come from another source. Change its row source first.')
        return
      }
      editor.update(el.id, {
        table: {
          ...el.table,
          collection: { scope: el.table.collection?.scope ?? 'related', ...el.table.collection, source: sourceId ?? null },
          columns: [...el.table.columns, { id: newId('c'), header: field.label, width: 1, bind: column }],
        },
      })
      editor.select([el.id])
      return
    }
    const patch = bindPatch(el, field)
    if (typeof patch === 'string') {
      notify(patch)
      return
    }
    editor.update(el.id, patch)
    editor.select([el.id])
    notify(`${el.name || 'Element'} now shows ${field.label}.`)
  }

  function dropOnPage(e: React.DragEvent) {
    const field = readField(e)
    if (!field) return
    e.preventDefault()
    const at = toMm(e.clientX, e.clientY)
    editor.add([makeField(template, field, at)])
  }

  // -- detected text from an imported PDF --------------------------------------------

  const used = new Set(template.import?.used ?? [])
  const detected = showDetected ? (template.import?.detected ?? []).filter((d) => !used.has(d.id)) : []

  function convertDetected(id: string) {
    const d = template.import?.detected?.find((x) => x.id === id)
    if (!d) return
    const el: TemplateElement = {
      id: newId('f'),
      type: 'text',
      name: d.text.slice(0, 40),
      role: 'static',
      text: d.text,
      x: round(d.x - 0.4),
      y: round(d.y - 0.3),
      w: round(d.w + 0.8),
      h: round(d.h + 0.6),
      style: { fontSize: d.fontSize, color: '#000000', background: '#ffffff', valign: 'middle', align: 'left' },
    }
    editor.setTemplate(
      { ...template, elements: [...template.elements, el], import: { ...template.import!, used: [...used, id] } },
      { select: [el.id] },
    )
    notify('The text is now an element over the page. Make it a variable field in the panel on the right.')
  }

  // -- rendering ------------------------------------------------------------------------

  const single = selection.length === 1 ? template.elements.find((e) => e.id === selection[0]) : undefined

  function decorate(el: TemplateElement) {
    const selected = selection.includes(el.id)
    const state = bindState(el)
    const label = el.type === 'table' ? (state === 'unbound' ? 'Table not connected' : null) : el.bind ? refLabel(el.bind, project) : el.tokens ? 'Merged fields' : 'Not connected'
    return (
      <div
        className="studio-el absolute inset-0"
        data-selected={selected || undefined}
        data-state={showMarkers ? state : undefined}
        onPointerDown={(e) => startMove(el, e)}
        onDoubleClick={(e) => {
          e.stopPropagation()
          if (el.type === 'text' && !el.locked) setEditing(el.id)
        }}
        onDragOver={(e) => {
          if (e.dataTransfer.types.includes(FIELD_MIME)) {
            e.preventDefault()
            e.currentTarget.setAttribute('data-drop', '')
          }
        }}
        onDragLeave={(e) => e.currentTarget.removeAttribute('data-drop')}
        onDrop={(e) => {
          e.currentTarget.removeAttribute('data-drop')
          dropOnElement(el, e)
        }}
      >
        {showMarkers && state !== 'static' && label && (
          <span data-inside={el.type === 'image' || el.y < 3 || undefined} className={cn('studio-chip', state === 'unbound' ? 'bg-amber-500' : 'bg-violet-600')}>
            {label}
          </span>
        )}
        {el.locked && selected && (
          <span className="studio-chip bg-slate-700">
            <Lock className="inline size-[1em]" /> Locked
          </span>
        )}
        {editing === el.id && (
          <InlineText
            el={el}
            onDone={(text) => {
              setEditing(null)
              if (text !== null && text !== el.text) editor.update(el.id, { text })
            }}
          />
        )}
        {selected && single?.id === el.id && !el.locked && editing !== el.id &&
          HANDLES.map((h) => (
            <span key={h} className="studio-handle" data-h={h} onPointerDown={(e) => startResize(el, h, e)} />
          ))}
      </div>
    )
  }

  return (
    <div className="relative h-full">
    <div
      ref={viewport}
      className="h-full overflow-auto bg-[radial-gradient(#d4d4e8_1px,transparent_1px)] [background-size:18px_18px]"
      onPointerDown={() => {
        if (!gesture.current) editor.select([])
      }}
    >
      <div className="flex min-h-full min-w-full items-center justify-center p-12" style={{ width: 'max-content' }}>
        <div
          ref={pageBox}
          className={cn('relative shadow-[0_20px_50px_-20px_rgba(30,27,75,0.35)] ring-1 ring-black/5 transition-opacity', !fitted && 'opacity-0')}
          style={{ width: template.page.width * scale, height: template.page.height * scale, borderRadius: (template.page.radius ?? 0) * scale } as CSSProperties}
          onDragOver={(e) => e.dataTransfer.types.includes(FIELD_MIME) && e.preventDefault()}
          onDrop={dropOnPage}
        >
          <div style={{ transform: `scale(${zoom})`, transformOrigin: 'top left', ['--zoom' as string]: zoom }} className={cn(showMarkers && 'studio-markers')}>
            <DocumentPage template={template} mode={preview ? 'preview' : 'design'} values={preview ?? undefined} decorate={decorate} />
            {detected.map((d) => (
              <button
                key={d.id}
                type="button"
                title={`Turn “${d.text}” into an element`}
                className="studio-detected absolute"
                style={{ left: `${d.x}mm`, top: `${d.y}mm`, width: `${d.w}mm`, height: `${d.h}mm` }}
                onPointerDown={(e) => e.stopPropagation()}
                onClick={() => convertDetected(d.id)}
              />
            ))}
          </div>
          {guides.x.map((x, i) => (
            <div key={`gx${i}`} className="pointer-events-none absolute top-0 bottom-0 w-px bg-rose-500" style={{ left: x * scale }} />
          ))}
          {guides.y.map((y, i) => (
            <div key={`gy${i}`} className="pointer-events-none absolute right-0 left-0 h-px bg-rose-500" style={{ top: y * scale }} />
          ))}
        </div>
      </div>

    </div>
      <div className="absolute right-4 bottom-4 flex items-center gap-0.5 rounded-xl border bg-background/95 p-1 shadow-lg backdrop-blur">
        <ZoomButton label="Zoom out" onClick={() => setZoom((z) => Math.max(0.2, z / 1.2))}>
          <Minus className="size-4" />
        </ZoomButton>
        <span className="w-12 text-center text-xs tabular-nums">{Math.round(zoom * 100)}%</span>
        <ZoomButton label="Zoom in" onClick={() => setZoom((z) => Math.min(6, z * 1.2))}>
          <Plus className="size-4" />
        </ZoomButton>
        <ZoomButton label="Fit to screen" onClick={fit}>
          <Maximize className="size-4" />
        </ZoomButton>
        <span className="ml-1 hidden items-center gap-1 border-l pl-2 text-[11px] text-muted-foreground xl:flex">
          <Type className="size-3" /> {template.page.width} × {template.page.height} mm
        </span>
      </div>
    </div>
  )
}

function ZoomButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick} className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground">
      {children}
    </button>
  )
}

function InlineText({ el, onDone }: { el: TemplateElement; onDone: (text: string | null) => void }) {
  const ref = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    ref.current?.focus()
    ref.current?.select()
  }, [])
  return (
    <textarea
      ref={ref}
      defaultValue={el.text ?? ''}
      aria-label="Edit text"
      onPointerDown={(e) => e.stopPropagation()}
      onBlur={(e) => onDone(e.target.value)}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.key === 'Escape') onDone(null)
        if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) (e.target as HTMLTextAreaElement).blur()
      }}
      className="absolute inset-0 z-10 resize-none border-0 bg-white/95 p-0 outline-none"
      style={{ ...textStyle(el.style), padding: el.style.padding ? `${el.style.padding}mm` : 0 }}
    />
  )
}

function round(v: number) {
  return Math.round(v * 10) / 10
}
