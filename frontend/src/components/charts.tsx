/**
 * Small dependency-free charts drawn with HTML and CSS.
 *
 * Conventions (from the data-viz guidelines): one hue for a single series,
 * thin bars with 4px rounded data-ends anchored to the baseline, a 2px gap
 * between bars, a hover tooltip on every mark, text in text colours rather
 * than the series colour, and status colours only with an icon and a label.
 */
import { type ReactNode, useState } from 'react'
import type { LucideIcon } from 'lucide-react'

import { cn } from '@/lib/utils'

const SERIES = 'var(--chart-1)'

export interface Datum {
  label: string
  value: number
  hint?: string
}

/** Vertical bars for an ordered category (grades, classes). */
export function ColumnChart({
  data,
  height = 180,
  format = (v: number) => String(v),
  ariaLabel,
  scaleMax,
  ticks = [],
}: {
  data: Datum[]
  height?: number
  format?: (value: number) => string
  ariaLabel: string
  /** Fixed top of the scale, e.g. 100 for percentages. Defaults to the largest value. */
  scaleMax?: number
  /** Values to draw as labelled gridlines. */
  ticks?: { value: number; label: string }[]
}) {
  const [active, setActive] = useState<number | null>(null)
  const max = scaleMax ?? Math.max(...data.map((d) => d.value), 1)
  const total = data.reduce((sum, d) => sum + d.value, 0)

  if (total === 0) {
    return <EmptyChart height={height} />
  }

  return (
    <figure aria-label={ariaLabel} className="m-0">
      <div
        className={cn('relative flex items-end gap-[2px] border-b border-border', ticks.length > 0 && 'pl-9')}
        style={{ height }}
        role="list"
      >
        {ticks.map((t) => (
          <div
            key={t.value}
            aria-hidden
            className="pointer-events-none absolute right-0 left-9 border-t border-dashed border-border"
            style={{ bottom: `${(t.value / max) * 100}%` }}
          >
            <span className="absolute -top-2 -left-9 w-8 text-right text-[10px] text-muted-foreground tabular-nums">
              {t.label}
            </span>
          </div>
        ))}
        {data.map((d, i) => {
          const pct = (d.value / max) * 100
          return (
            <div
              key={d.label}
              role="listitem"
              aria-label={`${d.label}: ${format(d.value)}`}
              tabIndex={0}
              className="group relative flex h-full flex-1 cursor-default items-end justify-center outline-none"
              onMouseEnter={() => setActive(i)}
              onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
            >
              <div
                className={cn('w-full max-w-10 rounded-t-[4px] transition-opacity', active !== null && active !== i && 'opacity-45')}
                style={{ height: `${Math.max(pct, d.value > 0 ? 1.5 : 0)}%`, background: SERIES }}
              />
              {active === i && (
                <div className="pointer-events-none absolute bottom-full z-10 mb-1.5 rounded-md border bg-popover px-2.5 py-1.5 text-xs whitespace-nowrap text-popover-foreground shadow-md">
                  <div className="font-medium">{d.label}</div>
                  <div className="text-muted-foreground tabular-nums">
                    {format(d.value)}
                    {d.hint ? ` · ${d.hint}` : ''}
                  </div>
                </div>
              )}
            </div>
          )
        })}
      </div>
      <div className={cn('mt-1.5 flex gap-[2px]', ticks.length > 0 && 'pl-9')} aria-hidden>
        {data.map((d) => (
          <div key={d.label} className="flex-1 truncate text-center text-[11px] text-muted-foreground">
            {d.label}
          </div>
        ))}
      </div>
    </figure>
  )
}

/** Sorted horizontal bars with the label and value as text beside each bar. */
export function BarList({
  data,
  format = (v: number) => String(v),
  ariaLabel,
  empty = 'Nothing to show.',
}: {
  data: (Datum & { badge?: ReactNode })[]
  format?: (value: number) => string
  ariaLabel: string
  empty?: string
}) {
  const max = Math.max(...data.map((d) => d.value), 1)
  if (data.length === 0) return <p className="py-6 text-center text-sm text-muted-foreground">{empty}</p>
  return (
    <ul aria-label={ariaLabel} className="grid gap-2.5">
      {data.map((d) => (
        <li key={d.label} className="grid gap-1" title={`${d.label}: ${format(d.value)}`}>
          <div className="flex items-center justify-between gap-2 text-sm">
            <span className="flex min-w-0 items-center gap-2">
              <span className="truncate">{d.label}</span>
              {d.badge}
            </span>
            <span className="shrink-0 font-medium tabular-nums">{format(d.value)}</span>
          </div>
          <div className="h-2 rounded-full bg-muted">
            <div className="h-full rounded-full" style={{ width: `${(d.value / max) * 100}%`, background: SERIES }} />
          </div>
        </li>
      ))}
    </ul>
  )
}

export interface Segment {
  key: string
  label: string
  value: number
  color: string
  icon: LucideIcon
}

/** One stacked bar for parts of a whole, with a labelled legend that doubles as the table. */
export function SegmentBar({ segments, ariaLabel }: { segments: Segment[]; ariaLabel: string }) {
  const [active, setActive] = useState<string | null>(null)
  const total = segments.reduce((sum, s) => sum + s.value, 0)
  if (total === 0) return <EmptyChart height={56} />
  const visible = segments.filter((s) => s.value > 0)

  return (
    <figure aria-label={ariaLabel} className="m-0 grid gap-4">
      <div className="flex h-3 gap-[2px] overflow-hidden rounded-[4px]">
        {visible.map((s) => (
          <div
            key={s.key}
            className={cn('h-full transition-opacity', active && active !== s.key && 'opacity-40')}
            style={{ width: `${(s.value / total) * 100}%`, background: s.color, minWidth: 3 }}
            onMouseEnter={() => setActive(s.key)}
            onMouseLeave={() => setActive(null)}
            title={`${s.label}: ${s.value} (${((s.value / total) * 100).toFixed(1)}%)`}
          />
        ))}
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3">
        {segments.map((s) => {
          const Icon = s.icon
          return (
            <div
              key={s.key}
              className={cn('flex items-start gap-2 rounded-md transition-opacity', active && active !== s.key && 'opacity-50')}
              onMouseEnter={() => setActive(s.key)}
              onMouseLeave={() => setActive(null)}
            >
              <span className="mt-1 size-2.5 shrink-0 rounded-[3px]" style={{ background: s.color }} aria-hidden />
              <div className="min-w-0">
                <dt className="flex items-center gap-1 text-xs text-muted-foreground">
                  <Icon className="size-3" aria-hidden />
                  {s.label}
                </dt>
                <dd className="m-0 text-sm font-semibold tabular-nums">
                  {s.value.toLocaleString('en-IN')}
                  <span className="ml-1 text-xs font-normal text-muted-foreground">
                    {((s.value / total) * 100).toFixed(1)}%
                  </span>
                </dd>
              </div>
            </div>
          )
        })}
      </dl>
    </figure>
  )
}

/** A single headline value against a target, e.g. fees collected. */
export function Meter({ value, label }: { value: number; label: string }) {
  const pct = Math.min(Math.max(value, 0), 100)
  return (
    <div className="grid gap-1.5" role="meter" aria-label={label} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
      <div className="h-2 overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full" style={{ width: `${pct}%`, background: SERIES }} />
      </div>
    </div>
  )
}

function EmptyChart({ height }: { height: number }) {
  return (
    <div
      className="flex items-center justify-center rounded-lg border border-dashed text-sm text-muted-foreground"
      style={{ height }}
    >
      No data yet
    </div>
  )
}
