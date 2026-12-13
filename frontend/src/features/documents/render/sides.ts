import type { Template, TemplateElement } from '../types'

export type Side = 'front' | 'back'

/** Every element of both sides. Ids are unique across them. */
export function allElements(t: Template): TemplateElement[] {
  return t.back ? [...t.elements, ...t.back.elements] : t.elements
}

/** One side as an ordinary template, so the canvas and renderer need not know about sides. */
export function sideView(t: Template, side: Side): Template {
  if (side === 'front' || !t.back) return t
  const { elements, ...look } = t.back
  return {
    ...t,
    elements,
    page: { width: t.page.width, height: t.page.height, radius: t.page.radius, ...look },
    import: undefined,
  }
}

/** Puts an edited side view back into the whole template. */
export function writeSide(t: Template, side: Side, view: Template): Template {
  if (side === 'front' || !t.back) return view
  const { width, height, radius, ...look } = view.page
  return { ...t, page: { ...t.page, width, height, radius }, back: { ...look, elements: view.elements } }
}
