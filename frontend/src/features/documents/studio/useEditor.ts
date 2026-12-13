import { useCallback, useEffect, useReducer, useRef, useState } from 'react'

import { patchProject } from '../api'
import { allElements, sideView, writeSide, type Side } from '../render/sides'
import type { Template, TemplateElement } from '../types'

/**
 * The builder's template state: edits, selection, undo/redo and autosave.
 *
 * Every discrete edit pushes the previous template onto the undo stack.
 * Continuous gestures (dragging, resizing) call `begin()` once and then
 * `update(..., { transient: true })`, so a whole drag undoes in one step.
 */

interface State {
  template: Template
  past: Template[]
  future: Template[]
  selection: string[]
  dirty: number
}

type Action =
  | { type: 'set'; apply: (t: Template) => Template; transient?: boolean; select?: string[] }
  | { type: 'begin' }
  | { type: 'undo' }
  | { type: 'redo' }
  | { type: 'select'; ids: string[] }
  | { type: 'reset'; template: Template }

const LIMIT = 100

function reducer(state: State, action: Action): State {
  switch (action.type) {
    case 'set': {
      const next = action.apply(state.template)
      const past = action.transient ? state.past : [...state.past, state.template].slice(-LIMIT)
      const ids = new Set(allElements(next).map((e) => e.id))
      return {
        template: next,
        past,
        future: action.transient ? state.future : [],
        selection: (action.select ?? state.selection).filter((id) => ids.has(id)),
        dirty: state.dirty + 1,
      }
    }
    case 'begin':
      return { ...state, past: [...state.past, state.template].slice(-LIMIT), future: [] }
    case 'undo': {
      const previous = state.past.at(-1)
      if (!previous) return state
      return { ...state, template: previous, past: state.past.slice(0, -1), future: [state.template, ...state.future], dirty: state.dirty + 1 }
    }
    case 'redo': {
      const next = state.future[0]
      if (!next) return state
      return { ...state, template: next, past: [...state.past, state.template], future: state.future.slice(1), dirty: state.dirty + 1 }
    }
    case 'select':
      return { ...state, selection: action.ids }
    case 'reset':
      return { template: action.template, past: [], future: [], selection: [], dirty: 0 }
  }
}

export type SaveState = 'saved' | 'saving' | 'unsaved' | 'error'

let counter = 0
export function newId(prefix = 'el') {
  counter += 1
  return `${prefix}${Date.now().toString(36)}${counter.toString(36)}`
}

export function useEditor(projectId: number, initial: Template, onSaved: (revision: number, template: Template) => void) {
  const [state, dispatch] = useReducer(reducer, { template: initial, past: [], future: [], selection: [], dirty: 0 })
  const [saveState, setSaveState] = useState<SaveState>('saved')
  const [saveError, setSaveError] = useState<string | null>(null)
  const latest = useRef(state.template)
  const savedDirty = useRef(0)
  const onSavedRef = useRef(onSaved)
  const inFlight = useRef<Promise<unknown> | null>(null)
  useEffect(() => {
    latest.current = state.template
    onSavedRef.current = onSaved
  })

  const save = useCallback(async () => {
    if (inFlight.current) await inFlight.current.catch(() => undefined)
    const dirtyAt = state.dirty
    if (dirtyAt === savedDirty.current) return
    setSaveState('saving')
    const sent = latest.current
    const request = patchProject(projectId, { template: sent })
    inFlight.current = request
    try {
      const result = await request
      savedDirty.current = dirtyAt
      setSaveError(null)
      setSaveState('saved')
      if ('revision' in result) onSavedRef.current(result.revision, sent)
    } catch (error) {
      setSaveState('error')
      setSaveError(error instanceof Error ? error.message : 'Could not save.')
    } finally {
      inFlight.current = null
    }
  }, [projectId, state.dirty])

  // Autosave shortly after the last change.
  useEffect(() => {
    if (state.dirty === savedDirty.current) return
    setSaveState('unsaved')
    const timer = window.setTimeout(() => void save(), 700)
    return () => window.clearTimeout(timer)
  }, [state.dirty, save])

  // Warn before leaving with unsaved changes.
  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (state.dirty !== savedDirty.current) e.preventDefault()
    }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [state.dirty])

  const [wantedSide, setWantedSide] = useState<Side>('front')
  const full = state.template
  // Undo can take the back side away while it is being looked at.
  const side: Side = wantedSide === 'back' && full.back ? 'back' : 'front'
  const template = sideView(full, side)

  /** Applies an edit to the side on screen. */
  const edit = (change: (view: Template) => Template, extra?: { transient?: boolean; select?: string[] }) =>
    dispatch({ type: 'set', apply: (t) => writeSide(t, side, change(sideView(t, side))), ...extra })

  const setSide = (next: Side) => {
    setWantedSide(next)
    dispatch({ type: 'select', ids: [] })
  }

  const api = {
    /** The side on screen, as a template of its own. */
    template,
    /** Both sides: what is saved and generated. */
    full,
    side,
    setSide,
    addBack: (back: NonNullable<Template['back']>) => {
      dispatch({ type: 'set', apply: (t) => ({ ...t, back }), select: [] })
      setWantedSide('back')
    },
    removeBack: () => {
      dispatch({ type: 'set', apply: ({ back: _removed, ...t }) => t, select: [] })
      setWantedSide('front')
    },
    selection: state.selection,
    selected: template.elements.filter((e) => state.selection.includes(e.id)),
    canUndo: state.past.length > 0,
    canRedo: state.future.length > 0,
    saveState,
    saveError,
    save,
    flush: save,
    select: (ids: string[]) => {
      // Picking an element from a list turns the card over to show it.
      const first = ids[0]
      if (first && !template.elements.some((e) => e.id === first) && allElements(full).some((e) => e.id === first)) {
        setWantedSide(side === 'front' ? 'back' : 'front')
      }
      dispatch({ type: 'select', ids })
    },
    begin: () => dispatch({ type: 'begin' }),
    undo: () => dispatch({ type: 'undo' }),
    redo: () => dispatch({ type: 'redo' }),
    reset: (t: Template) => {
      savedDirty.current = 0
      dispatch({ type: 'reset', template: t })
      setSaveState('saved')
    },
    setTemplate: (t: Template, opts?: { transient?: boolean; select?: string[] }) => edit(() => t, opts),
    setPage: (patch: Partial<Template['page']>) => edit((t) => ({ ...t, page: { ...t.page, ...patch } })),
    update: (ids: string | string[], patch: Partial<TemplateElement> | ((el: TemplateElement) => Partial<TemplateElement>), opts?: { transient?: boolean }) => {
      const set = new Set(Array.isArray(ids) ? ids : [ids])
      edit(
        (t) => ({
          ...t,
          elements: t.elements.map((el) => {
            if (!set.has(el.id)) return el
            const p = typeof patch === 'function' ? patch(el) : patch
            return { ...el, ...p, style: p.style ? { ...el.style, ...p.style } : el.style }
          }),
        }),
        { transient: opts?.transient },
      )
    },
    add: (elements: TemplateElement[]) => edit((t) => ({ ...t, elements: [...t.elements, ...elements] }), { select: elements.map((e) => e.id) }),
    remove: (ids: string[]) => edit((t) => ({ ...t, elements: t.elements.filter((e) => !ids.includes(e.id)) }), { select: [] }),
    duplicate: (ids: string[]) => {
      const copies = template.elements
        .filter((e) => ids.includes(e.id))
        .map((e) => ({ ...structuredClone(e), id: newId(e.type[0]), x: e.x + 2, y: e.y + 2, name: e.name ? `${e.name} copy` : e.name }))
      edit((t) => ({ ...t, elements: [...t.elements, ...copies] }), { select: copies.map((c) => c.id) })
    },
    reorder: (id: string, where: 'front' | 'back' | 'forward' | 'backward') => {
      const list = [...template.elements]
      const index = list.findIndex((e) => e.id === id)
      if (index < 0) return
      const [el] = list.splice(index, 1)
      if (!el) return
      const target =
        where === 'front' ? list.length : where === 'back' ? 0 : where === 'forward' ? Math.min(list.length, index + 1) : Math.max(0, index - 1)
      list.splice(target, 0, el)
      edit((t) => ({ ...t, elements: list }))
    },
  }
  return api
}

export type Editor = ReturnType<typeof useEditor>
