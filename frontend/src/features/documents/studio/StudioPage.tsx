import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  ChevronLeft,
  ChevronRight,
  CloudOff,
  Database,
  Eye,
  FileStack,
  Loader2,
  PenTool,
  Redo2,
  ScanText,
  Sparkles,
  Tags,
  Undo2,
  X,
} from 'lucide-react'

import { ErrorAlert } from '@/components/common'
import { FullPageSpinner } from '@/components/FullPage'
import { Button } from '@/components/ui/button'
import { useCurrentUser } from '@/features/auth/currentUser'
import { ApiError, apiFetch } from '@/lib/api'
import { cn } from '@/lib/utils'

import type { PreviewResponse } from '../api'
import { generate, keys, patchProject, previewRecord, uploadAsset, useProject, useProjectCache, useReadiness, useStudioMeta } from '../api'
import { DataWorkspace } from '../data/DataWorkspace'
import { DraftsWorkspace } from '../drafts/DraftsWorkspace'
import { fieldCatalogue } from '../fields'
import { STUDIO_ROLES } from '../home/BuildToday'
import type { ComputedField, Project, Readiness, StudioMeta, Template, TemplateElement } from '../types'
import { Canvas } from './Canvas'
import { ComputedDialog } from './ComputedDialog'
import { Inspector } from './Inspector'
import { LeftPanel } from './LeftPanel'
import { ReadinessPanel } from './ReadinessPanel'
import { TemplateDialog } from './TemplateDialog'
import type { Editor } from './useEditor'
import { SideSwitch } from './SideSwitch'
import { useEditor } from './useEditor'

type Mode = 'design' | 'data' | 'drafts'

export function StudioPage() {
  const user = useCurrentUser()
  const id = Number(useParams().projectId)
  const project = useProject(id)
  const meta = useStudioMeta()
  if (!STUDIO_ROLES.has(user.role ?? '')) {
    return <Blocked text="The document studio is for the principal, administrators and class coordinators." />
  }
  if (project.isError || meta.isError) {
    return <Blocked text={<ErrorAlert error={project.error ?? meta.error} fallback="Could not open this project." />} />
  }
  if (!project.data || !meta.data) return <FullPageSpinner />
  return <Studio key={project.data.id} project={project.data} meta={meta.data} />
}

function Blocked({ text }: { text: ReactNode }) {
  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-4 p-6 text-center">
      <div className="max-w-md text-sm text-muted-foreground">{text}</div>
      <Link to="/documents" className="text-sm font-medium text-primary hover:underline">
        Back to documents
      </Link>
    </div>
  )
}

interface Toast {
  id: number
  text: string
}

function Studio({ project, meta }: { project: Project; meta: StudioMeta }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const params = useParams()
  const [inspectorWidth, setInspectorWidth] = useState(304)

  function startResizeInspector(e: React.PointerEvent<HTMLDivElement>) {
    e.preventDefault()
    const startX = e.clientX
    const startWidth = inspectorWidth
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
    const onMove = (ev: PointerEvent) => {
      const next = Math.min(640, Math.max(260, startWidth + (startX - ev.clientX)))
      setInspectorWidth(next)
    }
    const onUp = () => {
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
  }
  const [search, setSearch] = useSearchParams()
  const mode: Mode = params['*'] === 'data' ? 'data' : params['*']?.startsWith('drafts') ? 'drafts' : 'design'
  const [dataFocus, setDataFocus] = useState<{ source: number; query?: string } | null>(null)
  const writeCache = useProjectCache(project.id)

  // The cached project follows every save, so reopening the studio starts
  // from what was last saved.
  const onSaved = useCallback(
    (revision: number, template: Template) => {
      client.setQueryData<Project>(keys.project(project.id), (p) => (p ? { ...p, revision, template } : p))
    },
    [client, project.id],
  )
  const editor = useEditor(project.id, project.template, onSaved)
  const editorRef = useRef(editor)
  useEffect(() => {
    editorRef.current = editor
  })
  const readiness = useReadiness(project.id, project.revision)
  const fields = useMemo(() => fieldCatalogue(project, readiness.data), [project, readiness.data])

  // Leaving the studio saves what is pending.
  useEffect(() => () => void editorRef.current.flush(), [])

  // -- notifications ---------------------------------------------------------------
  const [toasts, setToasts] = useState<Toast[]>([])
  const notify = useCallback((text: string) => {
    const toast = { id: Date.now() + Math.random(), text }
    setToasts((t) => [...t.slice(-2), toast])
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== toast.id)), 5000)
  }, [])

  // -- dialogs ---------------------------------------------------------------------
  const [templateDialog, setTemplateDialog] = useState<null | 'starters' | 'import'>(search.get('import') === '1' ? 'import' : null)
  useEffect(() => {
    if (search.get('import') === '1') {
      search.delete('import')
      setSearch(search, { replace: true })
    }
  }, [search, setSearch])
  const [computed, setComputed] = useState<null | { initial: ComputedField | null; bindTo?: { element: string; cell?: { row: string; col: number } } }>(null)
  const [readyOpen, setReadyOpen] = useState(false)
  const [generating, setGenerating] = useState(false)

  // -- preview with real records -----------------------------------------------------
  const [previewOn, setPreviewOn] = useState(false)
  const [previewIndex, setPreviewIndex] = useState(1)
  const [previewData, setPreviewData] = useState<PreviewResponse | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  useEffect(() => {
    if (!previewOn || mode !== 'design') return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      previewRecord(project.id, editor.full, previewIndex, controller.signal)
        .then((data) => {
          setPreviewData(data)
          setPreviewError(null)
        })
        .catch((e: unknown) => {
          if (controller.signal.aborted) return
          setPreviewError(e instanceof Error ? e.message : 'Preview failed.')
        })
    }, 300)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [previewOn, previewIndex, editor.full, project.id, project.revision, mode])

  // -- actions -----------------------------------------------------------------------
  async function saveComputed(field: ComputedField, bindTo?: { element: string; cell?: { row: string; col: number } }) {
    const list = project.computed_fields.some((c) => c.id === field.id)
      ? project.computed_fields.map((c) => (c.id === field.id ? field : c))
      : [...project.computed_fields, field]
    try {
      const result = await patchProject(project.id, { computed_fields: list })
      if ('sources' in result) writeCache(result)
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Could not save the computed field.')
      return
    }
    setComputed(null)
    if (!bindTo) return
    const ref = `calc.${field.id}`
    const target = editor.template.elements.find((e) => e.id === bindTo.element)
    if (!target) return
    if (target.type === 'table') {
      const cell = bindTo.cell
      if (!cell || !target.table) return
      editor.update(target.id, (el) => ({
        table: {
          ...el.table!,
          rows: (el.table!.rows ?? []).map((r) =>
            r.id === cell.row ? { ...r, cells: r.cells.map((c, i) => (i === cell.col ? { ...c, bind: ref, variable: true } : c)) } : r,
          ),
        },
      }))
    } else {
      editor.update(target.id, { bind: ref, role: 'computed', tokens: undefined })
    }
  }

  async function deleteComputed(id: string) {
    try {
      const result = await patchProject(project.id, { computed_fields: project.computed_fields.filter((c) => c.id !== id) })
      if ('sources' in result) writeCache(result)
      setComputed(null)
      notify('Computed field deleted. Anything that showed it is now marked as not connected.')
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Could not delete the computed field.')
    }
  }

  async function createComputed(list: ComputedField[]) {
    try {
      const result = await patchProject(project.id, { computed_fields: [...project.computed_fields, ...list] })
      if ('sources' in result) writeCache(result)
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Could not create the computed fields.')
    }
  }

  async function uploadImage(file: File) {
    try {
      const asset = await uploadAsset(project.id, file)
      return asset.id
    } catch (e) {
      notify(e instanceof Error ? e.message : 'Could not upload the image.')
      return null
    }
  }

  async function runGenerate() {
    setGenerating(true)
    try {
      await editor.flush()
      const run = await generate(project.id)
      setReadyOpen(false)
      await client.invalidateQueries({ queryKey: keys.runs(project.id) })
      writeCache(await apiFetch<Project>(`/documents/projects/${project.id}/`))
      navigate(`/studio/${project.id}/drafts?run=${run.id}`)
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        void client.invalidateQueries({ queryKey: keys.readiness(project.id) })
        notify('Generation stopped: some problems must be fixed first.')
      } else {
        notify(e instanceof Error ? e.message : 'Generation failed.')
      }
    } finally {
      setGenerating(false)
    }
  }

  const goMode = (m: Mode) => {
    void editor.flush()
    navigate(m === 'design' ? `/studio/${project.id}` : `/studio/${project.id}/${m}`)
  }

  const selectElement = (elId: string) => {
    setReadyOpen(false)
    if (mode !== 'design') goMode('design')
    editor.select([elId])
  }

  useShortcuts(editor, mode === 'design' && !templateDialog && !computed)

  return (
    <div className="flex h-svh flex-col overflow-hidden bg-muted/40">
      <TopBar
        project={project}
        editor={editor}
        mode={mode}
        onMode={goMode}
        onRenamed={writeCache}
        readiness={readiness.data}
        readyOpen={readyOpen}
        setReadyOpen={setReadyOpen}
        generating={generating}
        onGenerate={() => void runGenerate()}
        onSelectElement={selectElement}
        onOpenData={() => {
          setReadyOpen(false)
          goMode('data')
        }}
        notify={notify}
      />

      {mode === 'design' && (
        <div className="grid min-h-0 flex-1" style={{ gridTemplateColumns: `264px minmax(0,1fr) ${inspectorWidth}px` }}>
          <aside className="min-h-0 border-r bg-background">
            <LeftPanel
              editor={editor}
              project={project}
              fields={fields}
              onImport={() => setTemplateDialog('import')}
              onTemplates={() => setTemplateDialog('starters')}
              onData={() => goMode('data')}
              onComputed={(f) => setComputed({ initial: f })}
            />
          </aside>
          <main className="relative flex min-h-0 min-w-0 flex-col">
            <DesignBar
              editor={editor}
              project={project}
              previewOn={previewOn}
              setPreviewOn={setPreviewOn}
              previewIndex={previewIndex}
              setPreviewIndex={setPreviewIndex}
              previewData={previewData}
              previewError={previewError}
            />
            <SideSwitch editor={editor} meta={meta} />
            <div className="min-h-0 flex-1">
              <Canvas
                key={editor.side}
                editor={editor}
                project={project}
                showMarkers={!previewOn}
                showDetected={!previewOn}
                preview={previewOn ? (previewData?.draft?.values ?? null) : null}
                notify={notify}
              />
            </div>
          </main>
          <aside className="relative flex min-h-0 border-l bg-background">
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize inspector"
              title="Drag to resize, double-click to reset"
              onPointerDown={startResizeInspector}
              onDoubleClick={() => setInspectorWidth(304)}
              className="absolute inset-y-0 -left-1 z-20 w-2 cursor-col-resize transition-colors hover:bg-primary/20 active:bg-primary/30"
            />
            <div className="min-h-0 flex-1 overflow-y-auto">
              <Inspector
                editor={editor}
                project={project}
                fields={fields}
                readiness={readiness.data}
                onComputed={(f, bindTo) => setComputed({ initial: f, bindTo })}
                onUploadImage={uploadImage}
                onCreateComputed={createComputed}
                notify={notify}
              />
            </div>
          </aside>
        </div>
      )}

      {mode === 'data' && (
        <div className="min-h-0 flex-1">
          <DataWorkspace project={project} meta={meta} readiness={readiness.data} onProject={writeCache} notify={notify} onDesign={() => goMode('design')} focus={dataFocus} />
        </div>
      )}

      {mode === 'drafts' && (
        <div className="min-h-0 flex-1">
          <DraftsWorkspace
            project={project}
            runParam={search.get('run')}
            onRun={(runId) => setSearch({ run: String(runId) }, { replace: true })}
            onGenerate={() => setReadyOpen(true)}
            onDesign={() => goMode('design')}
            onOpenData={(source, query) => {
              setDataFocus({ source, query })
              goMode('data')
            }}
            notify={notify}
          />
        </div>
      )}

      {templateDialog && (
        <TemplateDialog
          project={project}
          meta={meta}
          initialTab={templateDialog}
          onClose={() => setTemplateDialog(null)}
          beforeApply={() => editor.flush()}
          onApplied={(fresh, notes) => {
            writeCache(fresh)
            editor.reset(fresh.template)
            setTemplateDialog(null)
            if (mode !== 'design') goMode('design')
            notify(notes.length ? notes.join(' ') : 'Design applied. Connect its fields to your information.')
          }}
        />
      )}
      {computed && (
        <ComputedDialog
          project={project}
          fields={fields}
          initial={computed.initial}
          onClose={() => setComputed(null)}
          onSave={(f) => void saveComputed(f, computed.bindTo)}
          onDelete={computed.initial ? () => void deleteComputed(computed.initial!.id) : undefined}
        />
      )}

      <div className="pointer-events-none fixed bottom-5 left-1/2 z-50 grid w-full max-w-md -translate-x-1/2 gap-2 px-4" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className="pointer-events-auto flex items-start gap-3 rounded-xl bg-slate-900 px-4 py-3 text-sm text-white shadow-xl animate-in fade-in slide-in-from-bottom-2">
            <span className="flex-1">{t.text}</span>
            <button type="button" aria-label="Dismiss" onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="text-white/60 hover:text-white">
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}

// -- top bar -------------------------------------------------------------------------

const MODES: { value: Mode; label: string; icon: typeof PenTool }[] = [
  { value: 'design', label: 'Design', icon: PenTool },
  { value: 'data', label: 'Data & links', icon: Database },
  { value: 'drafts', label: 'Drafts', icon: FileStack },
]

function TopBar({
  project,
  editor,
  mode,
  onMode,
  onRenamed,
  readiness,
  readyOpen,
  setReadyOpen,
  generating,
  onGenerate,
  onSelectElement,
  onOpenData,
  notify,
}: {
  project: Project
  editor: Editor
  mode: Mode
  onMode: (m: Mode) => void
  onRenamed: (p: Project) => void
  readiness: Readiness | undefined
  readyOpen: boolean
  setReadyOpen: (v: boolean) => void
  generating: boolean
  onGenerate: () => void
  onSelectElement: (id: string) => void
  onOpenData: () => void
  notify: (text: string) => void
}) {
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!readyOpen) return
    const onDown = (e: PointerEvent) => {
      if (!panel.current?.contains(e.target as Node)) setReadyOpen(false)
    }
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setReadyOpen(false)
    document.addEventListener('pointerdown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [readyOpen, setReadyOpen])

  const errors = readiness?.config_issues.filter((i) => i.severity === 'error').length ?? 0
  const stale = project.latest_run && project.latest_run.project_revision !== project.revision

  return (
    <header className="relative z-30 flex h-14 shrink-0 items-center gap-3 border-b bg-background px-3">
      <Link
        to="/documents"
        aria-label="All documents"
        className="flex size-9 items-center justify-center rounded-xl text-muted-foreground hover:bg-muted hover:text-foreground"
        onClick={() => void editor.flush()}
      >
        <ArrowLeft className="size-5" />
      </Link>
      <div className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-500 text-white shadow-sm">
        <Tags className="size-4" />
      </div>
      <div className="min-w-0">
        <ProjectName project={project} onRenamed={onRenamed} notify={notify} />
        <div className="flex items-center gap-2 px-1.5 text-[11px] text-muted-foreground">
          <span>{project.kind_label}</span>
          <span aria-hidden>·</span>
          <SaveStatus editor={editor} />
        </div>
      </div>

      <nav className="absolute left-1/2 flex -translate-x-1/2 rounded-xl bg-muted p-1" aria-label="Studio sections">
        {MODES.map(({ value, label, icon: Icon }) => (
          <button
            key={value}
            type="button"
            onClick={() => onMode(value)}
            aria-current={mode === value ? 'page' : undefined}
            className={cn(
              'flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-all',
              mode === value ? 'bg-background text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            <Icon className="size-4" /> {label}
            {value === 'drafts' && project.latest_run && (
              <span className={cn('rounded-full px-1.5 text-[10px]', stale ? 'bg-amber-100 text-amber-800' : 'bg-primary/10 text-primary')}>
                {project.latest_run.summary.total}
              </span>
            )}
            {value === 'data' && project.sources.length > 0 && <span className="rounded-full bg-primary/10 px-1.5 text-[10px] text-primary">{project.sources.length}</span>}
          </button>
        ))}
      </nav>

      <div className="ml-auto flex items-center gap-1">
        {mode === 'design' && (
          <>
            <Button variant="ghost" size="icon" aria-label="Undo" title="Undo (Ctrl+Z)" disabled={!editor.canUndo} onClick={editor.undo}>
              <Undo2 />
            </Button>
            <Button variant="ghost" size="icon" aria-label="Redo" title="Redo (Ctrl+Shift+Z)" disabled={!editor.canRedo} onClick={editor.redo}>
              <Redo2 />
            </Button>
            <span className="mx-1 h-6 w-px bg-border" />
          </>
        )}
        <div ref={panel} className="relative">
          <Button
            size="lg"
            onClick={() => setReadyOpen(!readyOpen)}
            aria-expanded={readyOpen}
            className="rounded-full bg-gradient-to-r from-indigo-600 to-violet-600 px-4 text-white shadow-sm hover:opacity-95"
          >
            {generating ? <Loader2 className="animate-spin" /> : <Sparkles />}
            Generate
            {readiness && (
              <span className="ml-1 rounded-full bg-white/20 px-1.5 text-xs">
                {errors ? <AlertTriangle className="inline size-3" /> : readiness.objects}
              </span>
            )}
          </Button>
          {readyOpen && (
            <div className="absolute top-full right-0 mt-2 w-[380px] overflow-hidden rounded-2xl border bg-popover shadow-2xl animate-in fade-in zoom-in-95">
              <ReadinessPanel
                project={project}
                readiness={readiness}
                busy={generating}
                onGenerate={onGenerate}
                onSelectElement={onSelectElement}
                onOpenData={onOpenData}
              />
            </div>
          )}
        </div>
      </div>
    </header>
  )
}

function SaveStatus({ editor }: { editor: Editor }) {
  if (editor.saveState === 'error') {
    return (
      <button type="button" onClick={() => void editor.save()} className="flex items-center gap-1 text-red-600 hover:underline" title={editor.saveError ?? ''}>
        <CloudOff className="size-3" /> Not saved — retry
      </button>
    )
  }
  if (editor.saveState === 'saving' || editor.saveState === 'unsaved') {
    return (
      <span className="flex items-center gap-1">
        <Loader2 className="size-3 animate-spin" /> Saving…
      </span>
    )
  }
  return (
    <span className="flex items-center gap-1">
      <Check className="size-3" /> Saved
    </span>
  )
}

/** The project name, renamed in place like a document title. */
function ProjectName({ project, onRenamed, notify }: { project: Project; onRenamed: (p: Project) => void; notify: (t: string) => void }) {
  const [value, setValue] = useState(project.name)
  const [editing, setEditing] = useState(false)
  const shown = editing ? value : project.name

  async function commit() {
    setEditing(false)
    const name = value.trim()
    if (!name) {
      setValue(project.name)
      return
    }
    if (name === project.name) return
    try {
      const result = await patchProject(project.id, { name })
      if ('sources' in result) onRenamed(result)
    } catch (e) {
      setValue(project.name)
      notify(e instanceof Error ? e.message : 'Could not rename the project.')
    }
  }

  return (
    <input
      aria-label="Project name"
      value={shown}
      size={Math.max(8, Math.min(48, shown.length + 1))}
      onFocus={(e) => {
        setValue(project.name)
        setEditing(true)
        e.target.select()
      }}
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => void commit()}
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur()
        if (e.key === 'Escape') {
          setValue(project.name)
          setEditing(false)
          requestAnimationFrame(() => (e.target as HTMLInputElement).blur())
        }
      }}
      maxLength={160}
      className="max-w-[28rem] truncate rounded-md border border-transparent bg-transparent px-1.5 py-0.5 text-[15px] font-semibold outline-none hover:border-border focus:border-primary focus:bg-background focus:ring-2 focus:ring-primary/20"
    />
  )
}

// -- the strip above the canvas -----------------------------------------------------------

function DesignBar({
  editor,
  project,
  previewOn,
  setPreviewOn,
  previewIndex,
  setPreviewIndex,
  previewData,
  previewError,
}: {
  editor: Editor
  project: Project
  previewOn: boolean
  setPreviewOn: (v: boolean) => void
  previewIndex: number
  setPreviewIndex: (n: number) => void
  previewData: PreviewResponse | null
  previewError: string | null
}) {
  const detected = editor.template.import?.detected?.length ?? 0
  const used = editor.template.import?.used?.length ?? 0
  const total = previewData?.total ?? 0
  const draft = previewData?.draft
  const problems = draft?.issues.filter((i) => i.severity !== 'info') ?? []
  const [showProblems, setShowProblems] = useState(false)

  return (
    <div className="relative z-10 flex h-11 shrink-0 items-center gap-3 border-b bg-background/80 px-3 backdrop-blur">
      <button
        type="button"
        role="switch"
        aria-checked={previewOn}
        onClick={() => setPreviewOn(!previewOn)}
        className={cn(
          'flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium transition-colors',
          previewOn ? 'border-primary/30 bg-primary/10 text-primary' : 'hover:bg-muted',
        )}
      >
        <Eye className="size-3.5" /> Preview with real records
      </button>

      {previewOn && (
        <div className="flex min-w-0 items-center gap-2 text-xs">
          {previewError ? (
            <span className="text-red-600">{previewError}</span>
          ) : !project.sources.length ? (
            <span className="text-muted-foreground">Add information in Data & links to preview real documents.</span>
          ) : total === 0 ? (
            <span className="text-muted-foreground">{previewData ? 'The primary information has no records.' : 'Loading…'}</span>
          ) : (
            <>
              <Button variant="ghost" size="icon-xs" aria-label="Previous record" disabled={previewIndex <= 1} onClick={() => setPreviewIndex(previewIndex - 1)}>
                <ChevronLeft />
              </Button>
              <span className="tabular-nums">
                {Math.min(previewIndex, total)} / {total}
              </span>
              <Button variant="ghost" size="icon-xs" aria-label="Next record" disabled={previewIndex >= total} onClick={() => setPreviewIndex(previewIndex + 1)}>
                <ChevronRight />
              </Button>
              {draft && (
                <span className="min-w-0 truncate font-medium">
                  {draft.title || draft.identity || `Record ${draft.index}`}
                  {draft.identity && draft.title && <span className="ml-1 font-normal text-muted-foreground">· {draft.identity}</span>}
                </span>
              )}
              {problems.length > 0 && (
                <div className="relative">
                  <button
                    type="button"
                    onClick={() => setShowProblems(!showProblems)}
                    className="flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-medium text-amber-900 hover:bg-amber-200"
                  >
                    <AlertTriangle className="size-3" /> {problems.length} problem{problems.length === 1 ? '' : 's'}
                  </button>
                  {showProblems && (
                    <ul className="absolute top-full left-0 mt-1 grid w-80 gap-1 rounded-xl border bg-popover p-2 shadow-lg">
                      {problems.map((p, i) => (
                        <li key={i}>
                          <button
                            type="button"
                            className="w-full rounded-lg px-2 py-1 text-left hover:bg-muted"
                            onClick={() => {
                              if (p.element) editor.select([p.element])
                              setShowProblems(false)
                            }}
                          >
                            {p.message}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {!previewOn && detected > 0 && (
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <ScanText className="size-3.5 text-sky-600" /> {detected - used} detected text{detected - used === 1 ? '' : 's'} on the imported page: click one to turn it into a field.
        </span>
      )}
      {!previewOn && <Legend />}
    </div>
  )
}

function Legend() {
  return (
    <div className="ml-auto hidden items-center gap-3 text-[11px] text-muted-foreground xl:flex">
      <span className="flex items-center gap-1">
        <span className="size-2 rounded-full bg-slate-300" /> Static
      </span>
      <span className="flex items-center gap-1">
        <span className="size-2 rounded-full bg-violet-500" /> Connected
      </span>
      <span className="flex items-center gap-1">
        <span className="size-2 rounded-full bg-amber-500" /> Needs information
      </span>
    </div>
  )
}

// -- keyboard ------------------------------------------------------------------------

function isTyping(target: EventTarget | null) {
  const el = target as HTMLElement | null
  if (!el) return false
  return el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)
}

function useShortcuts(editor: Editor, active: boolean) {
  const ref = useRef(editor)
  useEffect(() => {
    ref.current = editor
  })
  useEffect(() => {
    if (!active) return
    const onKey = (e: KeyboardEvent) => {
      const ed = ref.current
      const mod = e.ctrlKey || e.metaKey
      if (mod && e.key.toLowerCase() === 's') {
        e.preventDefault()
        void ed.flush()
        return
      }
      if (isTyping(e.target)) return
      if (mod && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        if (e.shiftKey) ed.redo()
        else ed.undo()
        return
      }
      if (mod && e.key.toLowerCase() === 'y') {
        e.preventDefault()
        ed.redo()
        return
      }
      const movable = ed.selected.filter((el: TemplateElement) => !el.locked)
      if (mod && e.key.toLowerCase() === 'd' && ed.selection.length) {
        e.preventDefault()
        ed.duplicate(ed.selection)
        return
      }
      if (mod && e.key.toLowerCase() === 'a') {
        e.preventDefault()
        ed.select(ed.template.elements.filter((el) => !el.locked && !el.hidden).map((el) => el.id))
        return
      }
      if (e.key === 'Escape') {
        ed.select([])
        return
      }
      if ((e.key === 'Delete' || e.key === 'Backspace') && movable.length) {
        e.preventDefault()
        ed.remove(movable.map((el) => el.id))
        return
      }
      const step = e.shiftKey ? 5 : 0.5
      const delta: Record<string, [number, number]> = {
        ArrowLeft: [-step, 0],
        ArrowRight: [step, 0],
        ArrowUp: [0, -step],
        ArrowDown: [0, step],
      }
      const move = delta[e.key]
      if (move && movable.length) {
        e.preventDefault()
        const [dx, dy] = move
        ed.update(
          movable.map((el) => el.id),
          (el) => ({ x: Math.round((el.x + dx) * 10) / 10, y: Math.round((el.y + dy) * 10) / 10 }),
        )
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [active])
}
