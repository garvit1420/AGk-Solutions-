import { useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronDown, Search, Unlink } from 'lucide-react'

import { cn } from '@/lib/utils'

import type { FieldOption } from '../fields'
import { sampleText } from '../fields'

export function Section({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="border-b px-4 py-3.5 last:border-b-0">
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <h3 className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">{title}</h3>
        {action}
      </div>
      <div className="grid gap-2.5">{children}</div>
    </section>
  )
}

export function Row({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="grid grid-cols-[84px_1fr] items-center gap-2 text-sm">
      <span className="truncate text-xs text-muted-foreground" title={hint ?? label}>
        {label}
      </span>
      <div className="min-w-0">{children}</div>
    </label>
  )
}

const inputClass =
  'h-7 w-full min-w-0 rounded-md border border-input bg-background px-2 text-xs outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40'

/** A number field that commits on blur or Enter, so typing "1" on the way to "12" does not move anything. */
export function NumberField({
  value,
  onChange,
  step = 0.1,
  min,
  max,
  suffix,
  label,
}: {
  value: number | undefined
  onChange: (v: number) => void
  step?: number
  min?: number
  max?: number
  suffix?: string
  label?: string
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const shown = draft ?? (value === undefined ? '' : String(Math.round(value * 100) / 100))
  function commit() {
    if (draft === null) return
    const n = Number(draft)
    setDraft(null)
    if (draft.trim() === '' || Number.isNaN(n)) return
    onChange(Math.min(max ?? Infinity, Math.max(min ?? -Infinity, n)))
  }
  return (
    <div className="relative">
      <input
        aria-label={label}
        className={cn(inputClass, suffix && 'pr-7', 'tabular-nums')}
        inputMode="decimal"
        value={shown}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') commit()
          if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
            e.preventDefault()
            const delta = (e.key === 'ArrowUp' ? 1 : -1) * step * (e.shiftKey ? 10 : 1)
            onChange(Math.round(((value ?? 0) + delta) * 100) / 100)
          }
        }}
      />
      {suffix && <span className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 text-[10px] text-muted-foreground">{suffix}</span>}
    </div>
  )
}

export function TextField({ value, onChange, placeholder, label, multiline }: { value: string; onChange: (v: string) => void; placeholder?: string; label?: string; multiline?: boolean }) {
  if (multiline) {
    return (
      <textarea
        aria-label={label}
        className={cn(inputClass, 'h-auto min-h-16 py-1.5 leading-relaxed')}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    )
  }
  return <input aria-label={label} className={inputClass} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
}

export function SelectField<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; label?: string }) {
  return (
    <select aria-label={label} className={inputClass} value={value} onChange={(e) => onChange(e.target.value as T)}>
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  )
}

const SWATCHES = ['#0f172a', '#475569', '#ffffff', '#1e1b4b', '#4338ca', '#7c3aed', '#0f766e', '#b91c1c', '#c2410c', '#fbbf24', '#eef2ff', '#f8fafc']

export function ColorField({ value, onChange, allowNone, label }: { value: string | undefined; onChange: (v: string) => void; allowNone?: boolean; label?: string }) {
  const isHex = /^#[0-9a-f]{6}$/i.test(value ?? '')
  const isGradient = (value ?? '').includes('gradient')
  return (
    <div className="flex items-center gap-1.5">
      <label className="relative size-7 shrink-0 cursor-pointer overflow-hidden rounded-md border" style={{ background: value || 'transparent' }} title="Pick a colour">
        {!value && <span className="absolute inset-0 bg-[linear-gradient(45deg,transparent_45%,#ef4444_45%,#ef4444_55%,transparent_55%)]" />}
        <input type="color" aria-label={label} className="absolute inset-0 cursor-pointer opacity-0" value={isHex ? value : '#ffffff'} onChange={(e) => onChange(e.target.value)} />
      </label>
      <input
        aria-label={label ? `${label} value` : undefined}
        className={cn(inputClass, 'font-mono')}
        value={value ?? ''}
        placeholder={allowNone ? 'None' : '#000000'}
        onChange={(e) => onChange(e.target.value)}
        title={isGradient ? value : undefined}
      />
    </div>
  )
}

export function Swatches({ onPick }: { onPick: (c: string) => void }) {
  return (
    <div className="flex flex-wrap gap-1">
      {SWATCHES.map((c) => (
        <button key={c} type="button" aria-label={`Use ${c}`} onClick={() => onPick(c)} className="size-4 rounded-[4px] border border-black/10" style={{ background: c }} />
      ))}
    </div>
  )
}

export function Segmented<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode; title?: string; disabled?: boolean }[]; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex rounded-lg bg-muted p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          title={o.title}
          disabled={o.disabled}
          onClick={() => onChange(o.value)}
          className={cn(
            'flex flex-1 items-center justify-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-all disabled:opacity-40 [&_svg]:size-3.5',
            value === o.value ? 'bg-background text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-3 text-xs">
      <span className="text-muted-foreground">{label}</span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={cn('relative h-4.5 w-8 shrink-0 rounded-full transition-colors', checked ? 'bg-primary' : 'bg-input')}
      >
        <span className={cn('absolute top-0.5 left-0.5 size-3.5 rounded-full bg-white shadow transition-transform', checked && 'translate-x-3.5')} />
      </button>
    </label>
  )
}

/**
 * Chooses one attribute to show in an element: a searchable list grouped by
 * source, each with a sample value so the right column is easy to recognise.
 */
export function FieldPicker({
  value,
  options,
  onChange,
  placeholder = 'Choose information…',
  filter,
  label,
  allowClear = true,
}: {
  value: string | null | undefined
  options: FieldOption[]
  onChange: (ref: string | null, option?: FieldOption) => void
  placeholder?: string
  filter?: (o: FieldOption) => boolean
  label: string
  allowClear?: boolean
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const button = useRef<HTMLButtonElement>(null)
  const [rect, setRect] = useState<DOMRect | null>(null)
  const current = options.find((o) => o.ref === value)
  const list = useMemo(() => {
    const q = query.trim().toLowerCase()
    return options.filter((o) => (!filter || filter(o)) && (!q || `${o.group} ${o.label}`.toLowerCase().includes(q)))
  }, [options, filter, query])
  const groups = useMemo(() => {
    const map = new Map<string, FieldOption[]>()
    for (const o of list) map.set(o.group, [...(map.get(o.group) ?? []), o])
    return [...map.entries()]
  }, [list])

  useEffect(() => {
    if (!open) return
    const close = (e: PointerEvent) => {
      const target = e.target as HTMLElement
      if (!target.closest('[data-field-picker]') && target !== button.current && !button.current?.contains(target)) setOpen(false)
    }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])

  return (
    <>
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={() => {
          setRect(button.current!.getBoundingClientRect())
          setQuery('')
          setOpen((v) => !v)
        }}
        className={cn(
          'flex h-8 w-full min-w-0 items-center gap-1.5 rounded-md border px-2 text-left text-xs transition-colors',
          value && current ? 'border-violet-300 bg-violet-50 text-violet-900' : value ? 'border-red-300 bg-red-50 text-red-800' : 'border-dashed border-amber-400 bg-amber-50 text-amber-900',
        )}
      >
        <span className="min-w-0 flex-1 truncate">
          {current ? (
            <>
              <span className="text-violet-500">{current.group} · </span>
              {current.label}
            </>
          ) : value ? (
            'This information no longer exists'
          ) : (
            placeholder
          )}
        </span>
        <ChevronDown className="size-3.5 shrink-0 opacity-60" />
      </button>
      {open && rect &&
        createPortal(
          <div
            data-field-picker
            className="fixed z-50 flex max-h-[min(420px,70vh)] w-80 flex-col overflow-hidden rounded-xl border bg-popover shadow-2xl animate-in fade-in zoom-in-95"
            style={{ top: Math.min(rect.bottom + 4, window.innerHeight - 430), left: Math.min(rect.left, window.innerWidth - 330) }}
          >
            <div className="flex items-center gap-2 border-b px-3">
              <Search className="size-4 text-muted-foreground" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search fields"
                className="h-9 flex-1 bg-transparent text-sm outline-none"
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setOpen(false)
                  if (e.key === 'Enter' && list[0]) {
                    onChange(list[0].ref, list[0])
                    setOpen(false)
                  }
                }}
              />
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-1">
              {groups.length === 0 && <p className="px-3 py-6 text-center text-xs text-muted-foreground">No matching information. Add a source in Data & links.</p>}
              {groups.map(([group, items]) => (
                <div key={group} className="mb-1">
                  <div className="sticky top-0 bg-popover px-2 pt-1.5 pb-1 text-[10px] font-semibold tracking-wider text-muted-foreground uppercase">
                    {group}
                    {items[0]?.unreachable && <span className="ml-1 text-amber-600 normal-case">· not linked yet</span>}
                    {items[0]?.collection && <span className="ml-1 text-sky-600 normal-case">· many per document</span>}
                  </div>
                  {items.map((o) => (
                    <button
                      key={o.ref}
                      type="button"
                      onClick={() => {
                        onChange(o.ref, o)
                        setOpen(false)
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-muted"
                    >
                      <span className="min-w-0 flex-1 truncate">{o.label}</span>
                      {o.sample !== undefined && o.sample !== null && (
                        <span className="max-w-28 truncate text-xs text-muted-foreground">{sampleText(o.sample)}</span>
                      )}
                      {o.ref === value && <Check className="size-3.5 text-primary" />}
                    </button>
                  ))}
                </div>
              ))}
            </div>
            {allowClear && value && (
              <button
                type="button"
                onClick={() => {
                  onChange(null)
                  setOpen(false)
                }}
                className="flex items-center gap-2 border-t px-3 py-2 text-left text-xs text-muted-foreground hover:bg-muted"
              >
                <Unlink className="size-3.5" /> Disconnect
              </button>
            )}
          </div>,
          document.body,
        )}
    </>
  )
}
