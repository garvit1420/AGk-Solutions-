import { useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'

import { cn } from '@/lib/utils'

import type { Side } from '../render/sides'
import type { StudioMeta } from '../types'
import { newId, type Editor } from './useEditor'

/** Front / Back tabs over the canvas, and adding or removing the back side. */
export function SideSwitch({ editor, meta }: { editor: Editor; meta: StudioMeta }) {
  const [choosing, setChoosing] = useState(false)
  const { page } = editor.full
  const hasBack = Boolean(editor.full.back)

  function add(suggested: boolean) {
    setChoosing(false)
    if (!suggested) return editor.addBack({ background: '#ffffff', elements: [] })
    const layout = meta.back_layouts[page.width > page.height ? 'landscape' : 'portrait']
    const sx = page.width / layout.width
    const sy = page.height / layout.height
    const s = Math.min(sx, sy)
    editor.addBack({
      background: layout.background,
      elements: layout.elements.map((el) => ({
        ...el,
        id: newId('back'),
        x: el.x * sx,
        y: el.y * sy,
        w: el.w * sx,
        h: el.h * sy,
        style: el.style?.fontSize ? { ...el.style, fontSize: Math.round(el.style.fontSize * s * 10) / 10 } : el.style,
      })),
    })
  }

  const pill = 'flex items-center gap-1 rounded-full px-3 py-1 text-xs font-medium'
  return (
    <div className="flex items-center justify-center gap-2 border-b bg-background px-3 py-1.5">
      {hasBack ? (
        <>
          <div className="flex rounded-full bg-muted p-0.5">
            {(['front', 'back'] as Side[]).map((side) => (
              <button key={side} type="button" aria-pressed={editor.side === side} onClick={() => editor.setSide(side)} className={cn(pill, editor.side === side ? 'bg-background shadow-sm' : 'text-muted-foreground')}>
                {side === 'front' ? 'Front' : 'Back'}
              </button>
            ))}
          </div>
          {editor.side === 'back' && (
            <button
              type="button"
              onClick={() => window.confirm('Remove the back side and everything on it? Ctrl+Z brings it back.') && editor.removeBack()}
              className={cn(pill, 'text-muted-foreground hover:text-red-700')}
            >
              <Trash2 className="size-3.5" /> Remove back
            </button>
          )}
        </>
      ) : choosing ? (
        <>
          <span className="text-xs text-muted-foreground">Start the back with</span>
          <button type="button" onClick={() => add(true)} className={cn(pill, 'bg-primary text-primary-foreground')}>
            Suggested layout
          </button>
          <button type="button" onClick={() => add(false)} className={cn(pill, 'border')}>
            Blank page
          </button>
          <button type="button" onClick={() => setChoosing(false)} className={cn(pill, 'text-muted-foreground')}>
            Cancel
          </button>
        </>
      ) : (
        <button type="button" onClick={() => setChoosing(true)} className={cn(pill, 'text-primary hover:bg-primary/10')}>
          <Plus className="size-3.5" /> Add back side
        </button>
      )}
    </div>
  )
}
