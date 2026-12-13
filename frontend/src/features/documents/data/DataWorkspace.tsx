import { useEffect, useRef, useState } from 'react'
import { AlertCircle, Building2, FileSpreadsheet, FolderOpen, Images, Link2, Loader2, Plus, Star, Upload } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

import { addSchoolSource, uploadSource } from '../api'
import type { DataSource, Project, Readiness, StudioMeta } from '../types'
import { Connections } from './Connections'
import { SchoolSourceDialog } from './SchoolSourceDialog'
import { sourceIcon } from './sourceIcon'
import { SourceView } from './SourceView'

const IMAGE = /\.(jpe?g|png|webp)$/i


/**
 * Groups dropped files into uploads: all photographs together as one source,
 * every other file on its own.
 */
function batches(files: File[]): File[][] {
  const photos = files.filter((f) => IMAGE.test(f.name))
  const others = files.filter((f) => !IMAGE.test(f.name))
  return [...(photos.length ? [photos] : []), ...others.map((f) => [f])]
}

export function DataWorkspace({
  project,
  meta,
  readiness,
  onProject,
  notify,
  onDesign,
  focus,
}: {
  project: Project
  meta: StudioMeta
  readiness: Readiness | undefined
  onProject: (p: Project) => void
  notify: (text: string) => void
  onDesign: () => void
  focus?: { source: number; query?: string } | null
}) {
  const [selected, setSelected] = useState<number | 'links'>(
    focus?.source ?? (project.sources.length > 1 ? 'links' : (project.sources[0]?.id ?? 'links')),
  )
  useEffect(() => {
    if (focus?.source) setSelected(focus.source)
  }, [focus])
  const [uploading, setUploading] = useState<string | null>(null)
  const [schoolOpen, setSchoolOpen] = useState(false)
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement>(null)
  const current = typeof selected === 'number' ? project.sources.find((s) => s.id === selected) : undefined

  async function uploadFolder(files: File[]) {
    const photos = files.filter((f) => IMAGE.test(f.name))
    if (!photos.length) {
      notify('No images found in the folder. Use JPEG, PNG or WebP files.')
      return
    }
    await upload(photos)
  }

  async function upload(files: File[]) {
    let last: DataSource | null = null
    for (const group of batches(files)) {
      const label = group.length > 1 ? `${group.length} photos` : (group[0]?.name ?? 'file')
      setUploading(label)
      try {
        const result = await uploadSource(project.id, group)
        onProject(result.project)
        last = result.source
        if (result.source.status !== 'ready') notify(`${result.source.name}: ${result.source.message}`)
      } catch (e) {
        notify(`${label}: ${e instanceof Error ? e.message : 'Upload failed.'}`)
      }
    }
    setUploading(null)
    if (last) setSelected(last.id)
  }

  async function addSchool(dataset: string, params: Record<string, unknown>) {
    const result = await addSchoolSource(project.id, dataset, params)
    onProject(result.project)
    setSelected(result.source.id)
    setSchoolOpen(false)
  }

  const linkErrors = (readiness?.config_issues ?? []).filter((i) => i.code.startsWith('relationship') && i.severity !== 'info').length
  const unlinked = project.sources.filter((s) => s.status === 'ready' && readiness && !readiness.reachable.includes(String(s.id))).length

  return (
    <div
      className="grid h-full grid-cols-[288px_minmax(0,1fr)]"
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes('Files')) {
          e.preventDefault()
          setDragging(true)
        }
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setDragging(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        const files = [...e.dataTransfer.files]
        if (files.length) void upload(files)
      }}
    >
      <aside className="flex min-h-0 flex-col border-r bg-background">
        <div className="grid gap-2 border-b p-3">
          <button
            type="button"
            onClick={() => input.current?.click()}
            disabled={uploading !== null}
            className={cn(
              'flex flex-col items-center gap-1 rounded-xl border-2 border-dashed px-3 py-4 text-center transition-colors hover:border-primary/40 hover:bg-primary/5',
              dragging && 'border-primary bg-primary/5',
            )}
          >
            {uploading ? <Loader2 className="size-5 animate-spin text-primary" /> : <Upload className="size-5 text-primary" />}
            <span className="text-sm font-medium">{uploading ? `Reading ${uploading}…` : 'Upload information'}</span>
            <span className="text-[11px] text-muted-foreground">Excel, CSV, PDF tables, images or a .zip. Drop files here, or use the folder button below for student photos.</span>
          </button>
          <input
            ref={input}
            type="file"
            multiple
            accept={meta.accepted_extensions.join(',')}
            className="hidden"
            onChange={(e) => {
              const files = [...(e.target.files ?? [])]
              e.target.value = ''
              if (files.length) void upload(files)
            }}
          />
          {/* Folder picker — webkitdirectory sends every file in the chosen folder */}
          <input
            ref={folderInput}
            type="file"
            // @ts-expect-error – webkitdirectory is non-standard but widely supported
            webkitdirectory=""
            multiple
            className="hidden"
            onChange={(e) => {
              const files = [...(e.target.files ?? [])]
              e.target.value = ''
              if (files.length) void uploadFolder(files)
            }}
          />
          <div className="flex gap-1.5">
            <Button variant="outline" size="sm" className="flex-1" onClick={() => folderInput.current?.click()} disabled={uploading !== null}>
              <FolderOpen /> Upload photo folder
            </Button>
            <Button variant="outline" size="sm" className="flex-1" onClick={() => setSchoolOpen(true)}>
              <Building2 /> School records
            </Button>
          </div>
        </div>

        <nav className="min-h-0 flex-1 overflow-y-auto p-2" aria-label="Information sources">
          <button
            type="button"
            onClick={() => setSelected('links')}
            className={cn(
              'mb-2 flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm',
              selected === 'links' ? 'bg-primary/10 text-primary' : 'hover:bg-muted',
            )}
          >
            <Link2 className="size-4" />
            <span className="flex-1 font-medium">How it fits together</span>
            {linkErrors + unlinked > 0 ? (
              <span className="rounded-full bg-amber-100 px-1.5 text-[10px] font-semibold text-amber-800">{linkErrors + unlinked}</span>
            ) : (
              project.relationships.length > 0 && <span className="text-[11px] text-muted-foreground">{project.relationships.length}</span>
            )}
          </button>
          <p className="px-3 pb-1 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Sources</p>
          {project.sources.length === 0 && <p className="px-3 py-2 text-xs text-muted-foreground">Nothing uploaded yet.</p>}
          <ul className="grid gap-0.5">
            {project.sources.map((s) => {
              const reachable = !readiness || readiness.reachable.includes(String(s.id))
              return (
                <li key={s.id}>
                  <button
                    type="button"
                    onClick={() => setSelected(s.id)}
                    className={cn('flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left', selected === s.id ? 'bg-muted ring-1 ring-border' : 'hover:bg-muted/60')}
                  >
                    {sourceIcon(s)}
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-1 text-sm font-medium">
                        <span className="truncate">{s.name}</span>
                        {s.id === project.primary_source && <Star className="size-3 shrink-0 fill-amber-400 text-amber-400" aria-label="Primary" />}
                      </span>
                      <span className="block truncate text-[11px] text-muted-foreground">
                        {s.status === 'ready' ? `${s.record_count} records · ${s.columns.length} columns` : s.status === 'unsupported' ? 'Not supported yet' : 'Could not be read'}
                      </span>
                    </span>
                    {s.status !== 'ready' ? (
                      <AlertCircle className="size-4 text-red-500" />
                    ) : (
                      !reachable && <span className="rounded-full bg-amber-100 px-1.5 text-[10px] font-medium text-amber-800">not linked</span>
                    )}
                  </button>
                </li>
              )
            })}
          </ul>
        </nav>
      </aside>

      <section className="min-h-0 overflow-y-auto">
        {project.sources.length === 0 ? (
          <EmptyData onUpload={() => input.current?.click()} onSchool={() => setSchoolOpen(true)} />
        ) : current ? (
          <SourceView
            key={current.id}
            project={project}
            source={current}
            onProject={onProject}
            notify={notify}
            onDeleted={() => setSelected('links')}
            initialQuery={focus?.source === current.id ? focus.query : undefined}
          />
        ) : (
          <Connections project={project} meta={meta} readiness={readiness} onProject={onProject} notify={notify} onOpenSource={setSelected} onDesign={onDesign} />
        )}
      </section>

      {schoolOpen && <SchoolSourceDialog meta={meta} onClose={() => setSchoolOpen(false)} onAdd={addSchool} />}
    </div>
  )
}

function EmptyData({ onUpload, onSchool }: { onUpload: () => void; onSchool: () => void }) {
  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center px-6 py-16 text-center">
      <div className="relative mb-6">
        <div className="absolute -inset-6 rounded-full bg-gradient-to-br from-indigo-200/60 via-violet-200/50 to-sky-200/60 blur-2xl" />
        <div className="relative flex gap-2">
          {[FileSpreadsheet, Images, Building2].map((Icon, i) => (
            <div key={i} className="flex size-14 items-center justify-center rounded-2xl bg-background shadow-md ring-1 ring-black/5" style={{ transform: `rotate(${(i - 1) * 6}deg)` }}>
              <Icon className="size-6 text-primary" />
            </div>
          ))}
        </div>
      </div>
      <h2 className="text-xl font-semibold tracking-tight">Bring in your information</h2>
      <p className="mt-2 text-sm text-muted-foreground">
        Upload each file as it is: a student list, each subject’s marks, the exam timetable. For photos named by roll number, use the "Upload photo folder" button to upload the whole folder at once — the system maps file names to roll numbers automatically.
      </p>
      <div className="mt-6 flex gap-2">
        <Button size="lg" onClick={onUpload}>
          <Plus /> Upload files
        </Button>
        <Button size="lg" variant="outline" onClick={onSchool}>
          <Building2 /> Use college records
        </Button>
      </div>
    </div>
  )
}
