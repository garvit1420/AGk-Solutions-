import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, FoldHorizontal, LayoutGrid, Loader2, Printer, Square } from 'lucide-react'

import { ErrorAlert } from '@/components/common'
import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api'
import { cn } from '@/lib/utils'

import { useRun } from '../api'
import { DocumentPage } from '../render/DocumentPage'
import { sideView, type Side } from '../render/sides'
import type { DocFull, Template } from '../types'

type Layout = 'sheet' | 'single' | 'fold'

const A4 = { width: 210, height: 297 }
const SHEET_MARGIN = 10
const GAP = 4

/** How many copies of a page fit on an A4 sheet, in either orientation. */
function sheetGrid(page: Template['page']) {
  const fit = (sw: number, sh: number) => {
    const cols = Math.floor((sw - 2 * SHEET_MARGIN + GAP) / (page.width + GAP))
    const rows = Math.floor((sh - 2 * SHEET_MARGIN + GAP) / (page.height + GAP))
    return { cols, rows, per: cols * rows, sheet: { width: sw, height: sh } }
  }
  const portrait = fit(A4.width, A4.height)
  const landscape = fit(A4.height, A4.width)
  return landscape.per > portrait.per ? landscape : portrait
}

/**
 * The printable batch. Each document prints at its real size: one per page, or
 * several small cards tiled on A4 sheets with cut lines. Incomplete and blocked
 * drafts are left out unless they were asked for by id.
 */
export function StudioPrintPage() {
  const [params, setParams] = useSearchParams()
  const runId = Number(params.get('run'))
  const ids = params.get('ids')
  const run = useRun(runId || null)
  const docs = useQuery({
    queryKey: ['documents', 'print', runId, ids, params.get('approved')],
    queryFn: ({ signal }) =>
      apiFetch<DocFull[]>(`/documents/runs/${runId}/documents/`, {
        signal,
        query: ids ? { ids } : { status: 'ready,needs_review', ...(params.get('approved') === '1' ? { approved: 1 } : {}) },
      }),
    enabled: Boolean(runId),
  })
  const template = run.data?.template
  const twoSided = Boolean(template?.back)
  const grid = useMemo(() => (template ? sheetGrid(template.page) : null), [template])
  // Both sides next to each other on one face, to fold and laminate.
  const pair = useMemo(() => (template?.back ? { ...template.page, width: template.page.width * 2 } : null), [template])
  const pairGrid = useMemo(() => (pair ? sheetGrid(pair) : null), [pair])
  const canTile = Boolean(grid && grid.per > 1)
  const canFold = Boolean(pairGrid && pairGrid.per > 0)
  const asked = params.get('layout')
  const [chosen, setLayout] = useState<Layout>(asked === 'single' || asked === 'fold' ? asked : 'sheet')
  const layout: Layout = chosen === 'fold' && canFold ? 'fold' : chosen === 'sheet' && canTile ? 'sheet' : 'single'

  if (run.isError || docs.isError) {
    return (
      <div className="p-6">
        <ErrorAlert error={run.error ?? docs.error} fallback="Could not load the documents." />
      </div>
    )
  }
  if (!run.data || !template || !docs.data || !grid) {
    return (
      <div className="flex min-h-svh items-center justify-center">
        <Loader2 className="size-6 animate-spin text-primary" />
      </div>
    )
  }

  const list = docs.data
  const sides: Side[] = twoSided ? ['front', 'back'] : ['front']
  const tiled = layout !== 'single'
  const sheetOf = layout === 'fold' ? pairGrid! : grid
  const cell = layout === 'fold' ? pair! : template.page
  const pageSize = tiled ? sheetOf.sheet : cell
  const sheets: DocFull[][] = []
  if (tiled) for (let i = 0; i < list.length; i += sheetOf.per) sheets.push(list.slice(i, i + sheetOf.per))

  const face = (d: DocFull, side: Side) => <DocumentPage template={sideView(template, side)} mode="print" values={d.values} />
  const folded = (d: DocFull) => (
    <div style={{ display: 'flex' }}>
      {face(d, 'front')}
      {face(d, 'back')}
    </div>
  )

  /** One A4 face. Backs are mirrored left to right, so each lands behind its front. */
  const sheet = (items: DocFull[], side: Side | 'fold', key: string) => (
    <section
      key={key}
      className="relative bg-white shadow-md print:shadow-none"
      style={{ width: `${sheetOf.sheet.width}mm`, height: `${sheetOf.sheet.height}mm`, breakAfter: 'page', overflow: 'hidden' }}
    >
      <div
        style={{
          position: 'absolute',
          left: `${(sheetOf.sheet.width - (sheetOf.cols * cell.width + (sheetOf.cols - 1) * GAP)) / 2}mm`,
          top: `${(sheetOf.sheet.height - (sheetOf.rows * cell.height + (sheetOf.rows - 1) * GAP)) / 2}mm`,
          display: 'grid',
          gridTemplateColumns: `repeat(${sheetOf.cols}, ${cell.width}mm)`,
          gap: `${GAP}mm`,
        }}
      >
        {items.map((d, i) => (
          <div
            key={d.id}
            style={{
              gridColumn: side === 'back' ? sheetOf.cols - (i % sheetOf.cols) : (i % sheetOf.cols) + 1,
              gridRow: Math.floor(i / sheetOf.cols) + 1,
              outline: '0.2mm dashed #cbd5e1',
              outlineOffset: `${GAP / 2}mm`,
            }}
          >
            {side === 'fold' ? folded(d) : face(d, side)}
          </div>
        ))}
      </div>
    </section>
  )

  const choices = [
    canTile && (['sheet', `${grid.per} per A4 sheet`, LayoutGrid] as const),
    canFold && (['fold', 'Front beside back (fold)', FoldHorizontal] as const),
    (canTile || canFold) && (['single', twoSided ? 'One side per page' : 'One per page', Square] as const),
  ].filter((c): c is Exclude<typeof c, false> => c !== false)

  return (
    <div className="min-h-svh bg-muted/50 print:bg-white">
      <style>{`@page { size: ${pageSize.width}mm ${pageSize.height}mm; margin: 0 } @media print { html, body { background: #fff } }`}</style>
      <div className="sticky top-0 z-10 flex flex-wrap items-center gap-3 border-b bg-background px-4 py-2 print:hidden">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            if (window.history.length > 1) window.history.back()
            else window.close()
          }}
        >
          <ArrowLeft /> Back
        </Button>
        <span className="text-sm font-medium">
          {run.data.project.name} · {list.length} document{list.length === 1 ? '' : 's'}
        </span>
        {!ids && <span className="text-xs text-muted-foreground">Incomplete and blocked drafts are not printed.</span>}
        <div className="ml-auto flex items-center gap-2">
          {choices.length > 1 && (
            <div className="flex rounded-lg bg-muted p-0.5 text-xs">
              {choices.map(([value, label, Icon]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => {
                    setLayout(value)
                    params.set('layout', value)
                    setParams(params, { replace: true })
                  }}
                  className={cn('flex items-center gap-1 rounded-md px-2 py-1 font-medium', layout === value ? 'bg-background shadow-sm' : 'text-muted-foreground')}
                >
                  <Icon className="size-3.5" /> {label}
                </button>
              ))}
            </div>
          )}
          <Button size="sm" disabled={!list.length} onClick={() => window.print()}>
            <Printer /> Print / Save as PDF
          </Button>
        </div>
      </div>

      {twoSided && layout === 'sheet' && (
        <p className="border-b bg-amber-50 px-4 py-1.5 text-center text-xs text-amber-900 print:hidden">
          Sheets alternate fronts and backs. Print double-sided, flip on the {sheetOf.sheet.width > sheetOf.sheet.height ? 'short' : 'long'} edge, at 100% scale.
        </p>
      )}

      {list.length === 0 ? (
        <p className="p-10 text-center text-sm text-muted-foreground">No documents are ready to print.</p>
      ) : (
        <div className="flex flex-col items-center gap-6 py-6 print:block print:gap-0 print:py-0">
          {tiled
            ? sheets.flatMap((items, i) =>
                layout === 'fold' ? [sheet(items, 'fold', `${i}`)] : sides.map((side) => sheet(items, side, `${i}-${side}`)),
              )
            : list.flatMap((d) =>
                sides.map((side) => (
                  <section key={`${d.id}-${side}`} className="bg-white shadow-md print:shadow-none" style={{ breakAfter: 'page' }}>
                    {face(d, side)}
                  </section>
                )),
              )}
        </div>
      )}
    </div>
  )
}
