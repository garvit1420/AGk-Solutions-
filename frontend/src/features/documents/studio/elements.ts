import type { FieldOption } from '../fields'
import { sampleText } from '../fields'
import type { Template, TemplateElement } from '../types'
import { newId } from './useEditor'

/** Builders for new elements, sized relative to the page so they look right on a card or an A4 sheet. */

function unit(template: Template) {
  // Roughly 1 for an ID card, 2.5 for A4.
  return Math.max(1, Math.min(template.page.width, template.page.height) / 54)
}

function place(template: Template, w: number, h: number, at?: { x: number; y: number }) {
  const x = at ? at.x - w / 2 : (template.page.width - w) / 2
  const y = at ? at.y - h / 2 : (template.page.height - h) / 2
  return {
    x: Math.round(Math.max(0, Math.min(template.page.width - w, x)) * 10) / 10,
    y: Math.round(Math.max(0, Math.min(template.page.height - h, y)) * 10) / 10,
    w,
    h,
  }
}

export function makeText(template: Template, kind: 'heading' | 'text' = 'text', at?: { x: number; y: number }): TemplateElement {
  const u = unit(template)
  const heading = kind === 'heading'
  return {
    id: newId('t'),
    type: 'text',
    name: heading ? 'Heading' : 'Text',
    role: 'static',
    text: heading ? 'Heading' : 'Text',
    ...place(template, 30 * u, (heading ? 7 : 5) * u, at),
    style: { fontSize: (heading ? 11 : 7) * u, fontWeight: heading ? 700 : 400, color: '#0f172a', align: 'left', valign: 'middle' },
  }
}

export function makeField(template: Template, field: FieldOption | null, at?: { x: number; y: number }): TemplateElement {
  const u = unit(template)
  if (field?.kind === 'image') return makePhoto(template, field, at)
  const computed = field?.ref.startsWith('calc.')
  return {
    id: newId('f'),
    type: 'text',
    name: field?.label ?? 'New field',
    role: computed ? 'computed' : 'variable',
    bind: field?.ref ?? null,
    required: true,
    text: field ? sampleText(field.sample) || field.label : 'Field',
    ...place(template, 30 * u, 5 * u, at),
    style: { fontSize: 7 * u, fontWeight: 600, color: '#0f172a', align: 'left', valign: 'middle' },
  }
}

export function makeImage(template: Template, at?: { x: number; y: number }): TemplateElement {
  const u = unit(template)
  return {
    id: newId('i'),
    type: 'image',
    name: 'Image',
    role: 'static',
    src: { builtin: 'crest' },
    fit: 'contain',
    ...place(template, 12 * u, 12 * u, at),
    style: {},
  }
}

export function makePhoto(template: Template, field?: FieldOption | null, at?: { x: number; y: number }): TemplateElement {
  const u = unit(template)
  return {
    id: newId('p'),
    type: 'image',
    name: field?.label ? `Photo (${field.group})` : 'Photo',
    role: 'variable',
    bind: field?.ref ?? null,
    required: true,
    src: { builtin: 'avatar' },
    fit: 'cover',
    ...place(template, 18 * u, 22 * u, at),
    style: { borderRadius: 1.5 * u, background: '#eef2ff' },
  }
}

export function makeShape(template: Template, shape: 'rect' | 'ellipse' | 'line'): TemplateElement {
  const u = unit(template)
  const line = shape === 'line'
  return {
    id: newId('s'),
    type: 'shape',
    name: line ? 'Line' : shape === 'ellipse' ? 'Ellipse' : 'Rectangle',
    role: 'static',
    shape: line ? 'rect' : shape,
    ...place(template, (line ? 30 : 20) * u, line ? 0.4 : 14 * u),
    style: { background: line ? '#94a3b8' : '#e0e7ff', borderRadius: shape === 'rect' ? 1.5 * u : 0 },
  }
}

export function makeTable(template: Template, mode: 'fixed' | 'repeat'): TemplateElement {
  const u = unit(template)
  const cols = [
    { id: newId('c'), header: mode === 'repeat' ? 'Subject' : 'Item', width: 2 },
    { id: newId('c'), header: mode === 'repeat' ? 'Marks' : 'Value', width: 1, align: 'center' as const },
  ]
  return {
    id: newId('tb'),
    type: 'table',
    name: mode === 'repeat' ? 'Repeating table' : 'Table',
    role: mode === 'repeat' ? 'repeating' : 'static',
    ...place(template, Math.min(template.page.width - 10, 80 * u), 24 * u),
    style: { fontSize: 6 * u, color: '#0f172a', borderColor: '#cbd5e1', headerBackground: '#4338ca', headerColor: '#ffffff', stripe: '#f8fafc' },
    table:
      mode === 'repeat'
        ? { mode, columns: cols.map((c) => ({ ...c, bind: null })), collection: { source: null, scope: 'related' }, sample_rows: [['English', '78'], ['Mathematics', '91']] }
        : {
            mode,
            columns: cols,
            rows: [
              { id: newId('r'), cells: [{ text: 'Row 1' }, { text: '' }] },
              { id: newId('r'), cells: [{ text: 'Row 2' }, { text: '' }] },
            ],
          },
  }
}

/** Fill-in text such as "Name: ________" keeps its label when it becomes a field. */
export function prefixFromBlank(text: string | undefined) {
  const match = /^(.*?)[_.…\s]{3,}$/.exec(text ?? '')
  return match && /[_.…]{3}/.test(text ?? '') ? match[1] : null
}

/** Applies a field to an element dropped on, or chosen for, it. */
export function bindPatch(el: TemplateElement, field: FieldOption): Partial<TemplateElement> | string {
  if (el.type === 'image') {
    if (field.kind !== 'image') return 'Only photo fields can go into an image. Add a photo source and link it.'
    return { role: 'variable', bind: field.ref, required: el.required ?? true }
  }
  if (el.type === 'text') {
    const computed = field.ref.startsWith('calc.')
    const prefix = el.role === 'static' ? prefixFromBlank(el.text) : null
    return {
      role: computed ? 'computed' : 'variable',
      bind: field.ref,
      tokens: undefined,
      required: el.required ?? true,
      // The text is the design-time sample; a field without one keeps the element's own.
      text: sampleText(field.sample) || (el.role !== 'static' && el.text ? el.text : field.label),
      ...(prefix !== null ? { prefix } : {}),
      name: el.role === 'static' || !el.name ? field.label : el.name,
    }
  }
  return 'Drop fields on text, image or table elements.'
}
