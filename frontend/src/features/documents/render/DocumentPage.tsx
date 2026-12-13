import type { CSSProperties, ReactNode } from 'react'

import { assetUrl } from '../api'
import type { ElementStyle, ResolvedElementValue, Template, TemplateElement } from '../types'
import { Builtin } from './builtins'

/**
 * Draws a template at its real size in millimetres.
 *
 * The same component renders the builder canvas (mode "design"), thumbnails,
 * draft previews and printed output, so what is designed is exactly what is
 * printed. In "design" mode variable fields show their sample text; with
 * `values` they show the resolved information of one generated document.
 */

export const MM_TO_PX = 96 / 25.4

const FONT_STACKS: Record<string, string> = {
  sans: "'Geist Variable', 'Segoe UI', Arial, sans-serif",
  serif: "Georgia, 'Times New Roman', serif",
  mono: "ui-monospace, 'Cascadia Mono', Consolas, monospace",
  display: "'Trebuchet MS', 'Segoe UI', sans-serif",
}

export type RenderMode = 'design' | 'preview' | 'print'

interface DocumentPageProps {
  template: Template
  mode: RenderMode
  values?: Record<string, ResolvedElementValue>
  /** Draws an element's own UI on top of it (selection, field markers). */
  decorate?: (element: TemplateElement) => ReactNode
  /** Elements to leave out, e.g. the one being edited in place. */
  skip?: string
  className?: string
  style?: CSSProperties
}

export function fontStack(style: ElementStyle) {
  const base = FONT_STACKS[style.fontFamily ?? 'sans'] ?? FONT_STACKS.sans
  return style.fontName ? `"${style.fontName}", ${base}` : base
}

function boxStyle(style: ElementStyle): CSSProperties {
  const width = style.borderWidth ? `${style.borderWidth}mm` : undefined
  const sides = style.borderSides
  const border: CSSProperties = {}
  if (width) {
    const color = style.borderColor ?? '#000000'
    if (sides) {
      if (sides.includes('t')) border.borderTop = `${width} solid ${color}`
      if (sides.includes('r')) border.borderRight = `${width} solid ${color}`
      if (sides.includes('b')) border.borderBottom = `${width} solid ${color}`
      if (sides.includes('l')) border.borderLeft = `${width} solid ${color}`
    } else {
      border.border = `${width} solid ${color}`
    }
  }
  return {
    background: style.background || undefined,
    borderRadius: style.borderRadius ? `${style.borderRadius}mm` : undefined,
    opacity: style.opacity ?? undefined,
    ...border,
  }
}

export function textStyle(style: ElementStyle): CSSProperties {
  return {
    fontFamily: fontStack(style),
    fontSize: `${style.fontSize ?? 9}pt`,
    fontWeight: style.fontWeight ?? 400,
    fontStyle: style.italic ? 'italic' : undefined,
    textDecoration: style.underline ? 'underline' : undefined,
    textTransform: style.uppercase ? 'uppercase' : undefined,
    color: style.color ?? '#0f172a',
    textAlign: style.align ?? 'left',
    lineHeight: style.lineHeight ?? 1.2,
    letterSpacing: style.letterSpacing ? `${style.letterSpacing}pt` : undefined,
  }
}

const JUSTIFY = { top: 'flex-start', middle: 'center', bottom: 'flex-end' } as const

function Missing({ label }: { label: string }) {
  return (
    <span className="rounded-[0.6mm] bg-red-100 px-[0.8mm] text-[0.8em] font-medium text-red-700 outline outline-[0.2mm] outline-red-300 [font-style:normal]">
      {label}
    </span>
  )
}

function TextContent({ el, value, mode }: { el: TemplateElement; value?: ResolvedElementValue; mode: RenderMode }) {
  const variable = el.role === 'variable' || el.role === 'computed'
  let content: ReactNode
  if (!variable) {
    content = el.text
  } else if (value) {
    if (value.status === 'ok' || (value.text && value.status !== 'unbound')) content = value.text
    // An optional field that was deliberately left unconnected simply stays empty.
    else if (value.status === 'unbound' && el.required === false) content = ''
    else content = mode === 'print' ? '' : <Missing label={`Missing: ${el.name || 'field'}`} />
  } else {
    // Design: sample text with the prefix and suffix the real value will get.
    const sample = el.tokens ? el.text : el.text || el.name || 'Field'
    content = `${el.tokens ? '' : (el.prefix ?? '')}${sample}${el.tokens ? '' : (el.suffix ?? '')}`
  }
  return (
    <div
      style={{
        ...textStyle(el.style),
        display: 'flex',
        flexDirection: 'column',
        justifyContent: JUSTIFY[el.style.valign ?? 'middle'],
        width: '100%',
        height: '100%',
        padding: el.style.padding ? `${el.style.padding}mm` : undefined,
        whiteSpace: 'pre-wrap',
        overflowWrap: 'anywhere',
        overflow: 'hidden',
      }}
    >
      <div>{content}</div>
    </div>
  )
}

function ImageContent({ el, value, mode }: { el: TemplateElement; value?: ResolvedElementValue; mode: RenderMode }) {
  const fit = el.fit ?? 'contain'
  const img = (id: number) => (
    <img src={assetUrl(id)} alt="" draggable={false} style={{ width: '100%', height: '100%', objectFit: fit }} />
  )
  if (el.role === 'variable') {
    if (value?.asset) return img(value.asset)
    if (value && mode !== 'design') {
      return mode === 'print' ? null : (
        <div className="flex h-full w-full items-center justify-center bg-red-50 p-[1mm] text-center">
          <Missing label="Missing photo" />
        </div>
      )
    }
    return <Builtin name={el.src?.builtin ?? 'avatar'} />
  }
  if (el.src?.asset) return img(el.src.asset)
  if (el.src?.builtin) return <Builtin name={el.src.builtin} />
  return mode === 'design' ? (
    <div className="flex h-full w-full items-center justify-center bg-slate-100 text-[2.4mm] text-slate-400">Image</div>
  ) : null
}

function TableContent({ el, value, mode }: { el: TemplateElement; value?: ResolvedElementValue; mode: RenderMode }) {
  const table = el.table
  if (!table) return null
  const s = el.style
  const cols = table.columns
  const template = cols.map((c) => `${c.width ?? 1}fr`).join(' ')
  const border = `${0.25}mm solid ${s.borderColor ?? '#cbd5e1'}`
  const cellBase: CSSProperties = { padding: '0.9mm 1.6mm', borderBottom: border, borderRight: border, overflow: 'hidden' }

  let rows: { key: string; cells: ReactNode[] }[]
  if (table.mode === 'repeat') {
    const data = value?.rows ?? (mode === 'design' ? (table.sample_rows ?? [cols.map((c) => c.header)]) : [])
    rows = data.map((r, i) => ({ key: String(i), cells: r }))
  } else {
    rows = (table.rows ?? []).map((row) => ({
      key: row.id,
      cells: row.cells.map((cell, ci) => {
        if (!cell.bind && !cell.variable) return cell.text ?? ''
        const resolved = value?.cells?.[`${row.id}:${ci}`]
        if (resolved) {
          if (resolved.status === 'ok') return resolved.text
          return mode === 'print' ? '' : <Missing key={ci} label="Missing" />
        }
        return cell.sample ?? (cell.bind ? '•••' : '')
      }),
    }))
  }
  return (
    <div
      style={{
        ...textStyle(s),
        display: 'grid',
        gridTemplateColumns: template,
        alignContent: 'start',
        width: '100%',
        height: '100%',
        borderTop: border,
        borderLeft: border,
        overflow: 'hidden',
      }}
    >
      {cols.map((c) => (
        <div
          key={c.id}
          style={{
            ...cellBase,
            background: s.headerBackground ?? '#f1f5f9',
            color: s.headerColor ?? '#0f172a',
            fontWeight: 600,
            textAlign: c.align ?? 'left',
          }}
        >
          {c.header}
        </div>
      ))}
      {rows.map((row, ri) =>
        cols.map((c, ci) => (
          <div
            key={`${row.key}-${c.id}`}
            style={{
              ...cellBase,
              textAlign: c.align ?? 'left',
              background: s.stripe && ri % 2 === 1 ? s.stripe : undefined,
            }}
          >
            {row.cells[ci] ?? ''}
          </div>
        )),
      )}
      {rows.length === 0 && mode !== 'print' && (
        <div style={{ ...cellBase, gridColumn: `1 / span ${cols.length}`, color: '#94a3b8', fontStyle: 'italic' }}>
          No rows
        </div>
      )}
    </div>
  )
}

export function ElementBody({ el, value, mode }: { el: TemplateElement; value?: ResolvedElementValue; mode: RenderMode }) {
  if (el.type === 'text') return <TextContent el={el} value={value} mode={mode} />
  if (el.type === 'image') return <ImageContent el={el} value={value} mode={mode} />
  if (el.type === 'table') return <TableContent el={el} value={value} mode={mode} />
  return null
}

export function DocumentPage({ template, mode, values, decorate, skip, className, style }: DocumentPageProps) {
  const { page } = template
  return (
    <div
      className={className}
      style={{
        position: 'relative',
        width: `${page.width}mm`,
        height: `${page.height}mm`,
        background: page.background ?? '#ffffff',
        borderRadius: mode === 'print' ? undefined : page.radius ? `${page.radius}mm` : undefined,
        overflow: 'hidden',
        printColorAdjust: 'exact',
        WebkitPrintColorAdjust: 'exact',
        ...style,
      }}
    >
      {page.backgroundAsset && (
        <img
          src={assetUrl(page.backgroundAsset)}
          alt=""
          draggable={false}
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', opacity: page.backgroundOpacity ?? 1 }}
        />
      )}
      {template.elements.map((el) => {
        if (el.hidden || el.id === skip) return null
        const isShape = el.type === 'shape'
        return (
          <div
            key={el.id}
            data-element={el.id}
            style={{
              position: 'absolute',
              left: `${el.x}mm`,
              top: `${el.y}mm`,
              width: `${el.w}mm`,
              height: `${el.h}mm`,
              transform: el.rotation ? `rotate(${el.rotation}deg)` : undefined,
              ...boxStyle(el.style),
              borderRadius: isShape && el.shape === 'ellipse' ? '50%' : boxStyle(el.style).borderRadius,
              overflow: el.type === 'image' ? 'hidden' : undefined,
              boxSizing: 'border-box',
            }}
          >
            {!isShape && <ElementBody el={el} value={values?.[el.id]} mode={mode} />}
            {decorate?.(el)}
          </div>
        )
      })}
    </div>
  )
}

/** A template drawn small, for cards and lists. Scales to the given width in pixels. */
export function TemplateThumbnail({ template, width, className }: { template: Template; width: number; className?: string }) {
  const scale = width / (template.page.width * MM_TO_PX)
  const height = template.page.height * MM_TO_PX * scale
  return (
    <div className={className} style={{ width, height, position: 'relative', overflow: 'hidden' }} aria-hidden>
      <div style={{ transform: `scale(${scale})`, transformOrigin: 'top left', position: 'absolute', inset: 0, pointerEvents: 'none' }}>
        <DocumentPage template={template} mode="design" />
      </div>
    </div>
  )
}
