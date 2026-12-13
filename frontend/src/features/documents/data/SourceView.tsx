import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AlertCircle, ChevronLeft, ChevronRight, Download, Fingerprint, Loader2, RefreshCw, Search, Star, Trash2, Upload } from 'lucide-react'

import { Select } from '@/components/common'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { cn } from '@/lib/utils'

import { assetUrl, deleteSource, patchProject, replaceSource, updateSource, updateSourceCell, useSourceRecords } from '../api'
import { sampleText } from '../fields'
import type { DataSource, Project, SourceColumn } from '../types'
import { sourceIcon } from './sourceIcon'

const PAGE = 50

const KIND_LABEL: Record<SourceColumn['kind'], string> = {
  text: 'Text',
  number: 'Number',
  date: 'Date',
  image: 'Photo',
  empty: 'Empty',
}

/** A plain "read from N pages" is information; guessed or unread pages are a warning. */
function needsChecking(source: DataSource) {
  return source.kind !== 'spreadsheet' || Boolean(source.options.methods?.some((m) => m !== 'lines')) || source.message.includes('NOT read')
}

/** [79, 80, 81, 90] -> "rows 79–81, 90" */
function rowRanges(rows: number[]) {
  const parts: string[] = []
  for (let i = 0; i < rows.length; ) {
    let j = i
    while (rows[j + 1] === (rows[j] ?? 0) + 1) j += 1
    parts.push(i === j ? `${rows[i]}` : `${rows[i]}–${rows[j]}`)
    i = j + 1
  }
  return `row${rows.length === 1 ? '' : 's'} ${parts.join(', ')}`
}

/** One information source: what was extracted, and its records. */
export function SourceView({
  project,
  source,
  onProject,
  notify,
  onDeleted,
  initialQuery,
}: {
  project: Project
  source: DataSource
  onProject: (p: Project) => void
  notify: (t: string) => void
  onDeleted: () => void
  initialQuery?: string
}) {
  const [offset, setOffset] = useState(0)
  const [query, setQuery] = useState(initialQuery ?? '')
  const [search, setSearch] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [editing, setEditing] = useState<{ row: number; column: string } | null>(null)
  const replaceInput = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  useEffect(() => {
    const t = window.setTimeout(() => {
      setSearch(query.trim())
      setOffset(0)
    }, 250)
    return () => window.clearTimeout(t)
  }, [query])
  const records = useSourceRecords(source.id, offset, search)
  const isPrimary = project.primary_source === source.id
  const linkCount = project.relationships.filter((r) => r.left.source === source.id || r.right.source === source.id).length
  const usedColumns = new Set(
    project.relationships.flatMap((r) => [r.left.source === source.id ? r.left.column : null, r.right.source === source.id ? r.right.column : null]).filter(Boolean),
  )

  async function act(label: string, fn: () => Promise<void>) {
    setBusy(label)
    try {
      await fn()
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Something went wrong.')
    } finally {
      setBusy(null)
    }
  }

  const rename = (name: string) =>
    act('rename', async () => {
      if (!name.trim() || name.trim() === source.name) return
      onProject((await updateSource(source.id, { name: name.trim() })).project)
    })

  const replace = (files: File[]) =>
    act('replace', async () => {
      const result = await replaceSource(source.id, files)
      onProject(result.project)
      notify(
        result.source.status === 'ready'
          ? `${result.source.name} updated: ${result.source.record_count} records. Links and fields carry over; generate again to refresh the drafts.`
          : `${result.source.name}: ${result.source.message}`,
      )
    })

  const options = (body: Record<string, unknown>) =>
    act('options', async () => {
      onProject((await updateSource(source.id, body)).project)
      setOffset(0)
    })

  const remove = () =>
    act('delete', async () => {
      const used = linkCount ? ` It is used in ${linkCount} link${linkCount === 1 ? '' : 's'}, which will stop working.` : ''
      if (!window.confirm(`Remove “${source.name}” from this project?${used}`)) return
      onProject(await deleteSource(source.id))
      onDeleted()
    })

  const deleteRows = () =>
    act('delete-rows', async () => {
      const rows = [...picked]
      if (!window.confirm(`Delete ${rows.length} ${rows.length === 1 ? 'row' : 'rows'} from “${source.name}”? Replacing the file brings them back.`)) return
      const result = await updateSource(source.id, { delete_rows: rows })
      onProject(result.project)
      setPicked(new Set())
      void client.invalidateQueries({ queryKey: ['documents', 'source', source.id] })
    })

  const togglePicked = (row: number) =>
    setPicked((prev) => {
      const next = new Set(prev)
      if (next.has(row)) next.delete(row)
      else next.add(row)
      return next
    })

  const saveCell = (row: number, column: string, value: string) =>
    act('cell', async () => {
      const result = await updateSourceCell(source.id, row, column, value)
      onProject(result.project)
      setEditing(null)
      void client.invalidateQueries({ queryKey: ['documents', 'source', source.id] })
      notify('Saved. Generate again to refresh any document built from this row.')
    })

  const makePrimary = () =>
    act('primary', async () => {
      const result = await patchProject(project.id, { primary_source: source.id })
      if ('sources' in result) onProject(result)
      notify(`${source.name} now decides who gets a document: one for each of its ${source.record_count} records.`)
    })

  const data = records.data
  const columns = source.columns
  const total = data?.total ?? 0

  return (
    <div className="mx-auto grid max-w-6xl gap-6 p-6">
      <header className="flex flex-wrap items-start gap-4">
        <div className="flex size-11 items-center justify-center rounded-2xl bg-muted">{sourceIcon(source, 'size-5')}</div>
        <div className="min-w-0 flex-1">
          <input
            key={source.name}
            defaultValue={source.name}
            aria-label="Source name"
            onBlur={(e) => void rename(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
            className="w-full max-w-lg rounded-md border border-transparent bg-transparent px-1 text-xl font-semibold tracking-tight outline-none hover:border-border focus:border-primary focus:bg-background"
          />
          <p className="px-1 text-sm text-muted-foreground">
            {source.kind === 'school' ? (source.options.describe ?? 'College records') : source.original_filename}
            {source.status === 'ready' && <> · {source.record_count} records · {columns.length} columns</>}
            {source.extracted_at && <> · read {new Date(source.extracted_at).toLocaleString()}</>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isPrimary ? (
            <span className="flex items-center gap-1.5 rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800 ring-1 ring-amber-200">
              <Star className="size-3.5 fill-amber-400 text-amber-400" /> One document per record
            </span>
          ) : (
            source.status === 'ready' &&
            source.kind !== 'photos' && (
              <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => void makePrimary()} title="Generate one document for each record of this source">
                <Star /> Make primary
              </Button>
            )
          )}
          {source.kind === 'school' ? (
            <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => void replace([])}>
              {busy === 'replace' ? <Loader2 className="animate-spin" /> : <RefreshCw />} Refresh
            </Button>
          ) : (
            <>
              <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => replaceInput.current?.click()} title="Upload a corrected version; links and fields stay">
                {busy === 'replace' ? <Loader2 className="animate-spin" /> : <Upload />} Replace file
              </Button>
              <input
                ref={replaceInput}
                type="file"
                multiple={source.kind === 'photos'}
                className="hidden"
                onChange={(e) => {
                  const files = [...(e.target.files ?? [])]
                  e.target.value = ''
                  if (files.length) void replace(files)
                }}
              />
            </>
          )}
          {source.status === 'ready' && source.kind !== 'photos' && (
            <a
              href={`/api/documents/sources/${source.id}/export/`}
              download
              title="The table as read, to check or correct it in Excel"
              className={buttonVariants({ variant: 'outline', size: 'sm' })}
            >
              <Download /> Download as Excel
            </a>
          )}
          <Button variant="ghost" size="icon-sm" aria-label="Remove source" disabled={busy !== null} onClick={() => void remove()}>
            <Trash2 />
          </Button>
        </div>
      </header>

      {source.status !== 'ready' && (
        <div className="flex gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
          <AlertCircle className="size-5 shrink-0" />
          <div>
            <p className="font-medium">{source.status === 'unsupported' ? 'This kind of file cannot be read yet' : 'This file could not be read'}</p>
            <p className="mt-0.5">{source.message}</p>
            {source.status === 'unsupported' && <p className="mt-1 text-xs">Export the table to Excel or CSV and upload that, or replace this source with it.</p>}
          </div>
        </div>
      )}

      {source.status === 'ready' && source.message && (
        <p className={cn('flex gap-2 rounded-xl border px-4 py-3 text-sm', needsChecking(source) ? 'border-amber-200 bg-amber-50 text-amber-900' : 'bg-background text-muted-foreground')}>
          <AlertCircle className="mt-0.5 size-4 shrink-0" /> {source.message}
        </p>
      )}

      {source.status === 'ready' && !!source.options.skipped_count && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border bg-background px-4 py-3 text-sm">
          <p className="min-w-0 flex-1">
            {source.options.skipped_count} {source.options.skipped_count === 1 ? 'row has' : 'rows have'} only a serial number (
            {rowRanges(source.options.skipped_rows ?? [])}), {source.options.keep_serial_rows ? 'and they are counted as records.' : 'so they are not counted as records.'}
          </p>
          <Button variant="outline" size="sm" disabled={busy !== null} onClick={() => void options({ keep_serial_rows: !source.options.keep_serial_rows })}>
            {source.options.keep_serial_rows ? 'Skip them' : 'Keep them'}
          </Button>
        </div>
      )}

      {source.kind === 'spreadsheet' && source.status === 'ready' && (
        <div className="flex flex-wrap items-end gap-4 rounded-xl border bg-background px-4 py-3 text-sm">
          {(source.options.sheet_names?.length ?? 0) > 1 && (
            <label className="grid gap-1">
              <span className="text-xs font-medium text-muted-foreground">Sheet</span>
              <Select value={source.options.sheet ?? source.options.sheet_names?.[0]} onChange={(e) => void options({ sheet: e.target.value })} disabled={busy !== null}>
                {source.options.sheet_names!.map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </Select>
            </label>
          )}
          <label className="grid gap-1">
            <span className="text-xs font-medium text-muted-foreground">Headings are in row</span>
            <input
              type="number"
              min={1}
              max={50}
              key={source.options.header_row}
              defaultValue={source.options.header_row ?? 1}
              disabled={busy !== null}
              onBlur={(e) => Number(e.target.value) !== source.options.header_row && void options({ header_row: Number(e.target.value) })}
              onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
              className="h-8 w-20 rounded-lg border px-2 tabular-nums"
            />
          </label>
          <p className="max-w-md text-xs text-muted-foreground">Title rows above the headings are skipped automatically. Change this if the columns below look wrong.</p>
          {busy === 'options' && <Loader2 className="size-4 animate-spin text-primary" />}
        </div>
      )}

      {columns.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold">Attributes found</h3>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {columns.map((c) => (
              <div key={c.key} className={cn('rounded-xl border bg-background p-3', usedColumns.has(c.key) && 'border-primary/40 ring-1 ring-primary/20')}>
                <div className="flex items-center gap-1.5">
                  <span className="min-w-0 flex-1 truncate text-sm font-medium" title={c.label}>
                    {c.label}
                  </span>
                  {c.identifier && (
                    <span title="Every value is different: suitable for linking" className="flex items-center gap-0.5 rounded-full bg-emerald-50 px-1.5 text-[10px] font-medium text-emerald-700">
                      <Fingerprint className="size-3" /> ID
                    </span>
                  )}
                  <span className="rounded-full bg-muted px-1.5 text-[10px] text-muted-foreground">{KIND_LABEL[c.kind]}</span>
                </div>
                <p className="mt-1 truncate text-xs text-muted-foreground">{c.samples.slice(0, 3).map(sampleText).join(' · ') || '—'}</p>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  {c.filled < source.record_count ? <span className="text-amber-700">{source.record_count - c.filled} blank</span> : 'No blanks'} · {c.unique} distinct
                  {usedColumns.has(c.key) && <span className="text-primary"> · used in a link</span>}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {source.status === 'ready' && (
        <div className="overflow-hidden rounded-xl border bg-background">
          <div className="flex items-center gap-3 border-b px-3 py-2">
            <h3 className="text-sm font-semibold">Records</h3>
            <label className="relative ml-auto">
              <span className="sr-only">Search records</span>
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" className="h-8 w-56 rounded-lg border pr-2 pl-8 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/40" />
            </label>
            {picked.size > 0 && (
              <Button variant="destructive" size="sm" disabled={busy !== null} onClick={() => void deleteRows()}>
                {busy === 'delete-rows' ? <Loader2 className="animate-spin" /> : <Trash2 />} Delete {picked.size} {picked.size === 1 ? 'row' : 'rows'}
              </Button>
            )}
            <span className="text-xs text-muted-foreground tabular-nums">
              {total ? `${offset + 1}–${Math.min(offset + PAGE, total)} of ${total}` : '0'}
            </span>
            <Button variant="ghost" size="icon-sm" aria-label="Previous page" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
              <ChevronLeft />
            </Button>
            <Button variant="ghost" size="icon-sm" aria-label="Next page" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
              <ChevronRight />
            </Button>
          </div>
          {source.kind === 'photos' ? (
            <div className="grid grid-cols-[repeat(auto-fill,minmax(120px,1fr))] gap-3 p-3">
              {data?.records.map((r) => {
                const asset = String(r.photo ?? '').replace('asset:', '')
                return (
                  <figure key={String(r._row)} className="overflow-hidden rounded-lg border">
                    {asset && <img src={assetUrl(Number(asset))} alt={String(r.name ?? '')} loading="lazy" className="aspect-[3/4] w-full bg-muted object-cover" />}
                    <figcaption className="truncate px-2 py-1 text-xs" title={String(r.filename ?? '')}>
                      {String(r.name ?? r.filename ?? '')}
                    </figcaption>
                  </figure>
                )
              })}
            </div>
          ) : (
            <div className="max-h-[480px] overflow-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-muted/80 backdrop-blur">
                  <tr>
                    <th className="w-10 px-3 py-2">
                      <input
                        type="checkbox"
                        aria-label="Select all rows on this page"
                        disabled={!data?.records.length}
                        checked={!!data?.records.length && data.records.every((r) => picked.has(Number(r._row)))}
                        onChange={(e) =>
                          setPicked((prev) => {
                            const next = new Set(prev)
                            for (const r of data?.records ?? []) {
                              if (e.target.checked) next.add(Number(r._row))
                              else next.delete(Number(r._row))
                            }
                            return next
                          })
                        }
                      />
                    </th>
                    <th className="w-12 px-3 py-2 text-left text-xs font-medium text-muted-foreground">Row</th>
                    {columns.map((c) => (
                      <th key={c.key} className="px-3 py-2 text-left text-xs font-medium whitespace-nowrap">
                        {c.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data?.records.map((r) => (
                    <tr key={String(r._row)} className={cn('border-t hover:bg-muted/30', picked.has(Number(r._row)) && 'bg-red-50 hover:bg-red-50')}>
                      <td className="px-3 py-1.5">
                        <input type="checkbox" aria-label={`Select row ${String(r._row)}`} checked={picked.has(Number(r._row))} onChange={() => togglePicked(Number(r._row))} />
                      </td>
                      <td className="px-3 py-1.5 text-xs text-muted-foreground tabular-nums">{String(r._row ?? '')}</td>
                      {columns.map((c) => {
                        const row = Number(r._row)
                        const isEditing = editing?.row === row && editing.column === c.key
                        if (isEditing) {
                          return (
                            <td key={c.key} className="px-1.5 py-1">
                              <input
                                autoFocus
                                aria-label={`Edit ${c.label}, row ${row}`}
                                defaultValue={r[c.key] === null || r[c.key] === undefined ? '' : String(r[c.key])}
                                disabled={busy === 'cell'}
                                className="h-7 w-full min-w-24 rounded-md border px-1.5 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
                                onBlur={(e) => void saveCell(row, c.key, e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') e.currentTarget.blur()
                                  if (e.key === 'Escape') setEditing(null)
                                }}
                              />
                            </td>
                          )
                        }
                        return (
                          <td
                            key={c.key}
                            className={cn('max-w-64 truncate px-3 py-1.5 whitespace-nowrap', c.kind !== 'image' && 'cursor-text hover:bg-muted/60')}
                            title={c.kind !== 'image' ? 'Double-click to edit' : undefined}
                            onDoubleClick={() => c.kind !== 'image' && setEditing({ row, column: c.key })}
                          >
                            {r[c.key] === null || r[c.key] === undefined || r[c.key] === '' ? <span className="text-muted-foreground/50">—</span> : sampleText(r[c.key])}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
              {records.isPending && (
                <div className="flex justify-center p-6">
                  <Loader2 className="size-5 animate-spin text-primary" />
                </div>
              )}
              {data && data.records.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">No records match.</p>}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
