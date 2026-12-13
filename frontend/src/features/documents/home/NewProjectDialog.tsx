import { useState } from 'react'
import { FileUp, Loader2, Sparkles } from 'lucide-react'
import { useNavigate } from 'react-router'

import { ErrorAlert } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Modal } from '@/components/ui/overlay'
import { cn } from '@/lib/utils'

import { useCreateProject, useStudioMeta } from '../api'
import { TemplateThumbnail } from '../render/DocumentPage'
import type { DocumentKind } from '../types'
import { KIND_COPY } from './kinds'


const IMPORT = '__import__'

export function NewProjectDialog({
  kind,
  onClose,
  initialName = '',
}: {
  kind: DocumentKind | null
  onClose: () => void
  initialName?: string
}) {
  const meta = useStudioMeta()
  const create = useCreateProject()
  const navigate = useNavigate()
  const [name, setName] = useState(initialName)
  const [starter, setStarter] = useState<string | null>(null)
  const copy = kind ? KIND_COPY[kind] : null
  const starters = (meta.data?.starters ?? []).filter((s) => s.kind === kind || s.kind === null)
  const chosen = starter ?? (kind ? meta.data?.default_starter[kind] : null) ?? null

  function submit() {
    if (!kind) return
    const isImport = chosen === IMPORT
    create.mutate(
      { name: name.trim() || copy!.examples[0] || copy!.title, kind, starter: isImport ? (kind === 'id_card' ? 'blank-card' : 'blank-a4') : (chosen ?? undefined) },
      { onSuccess: (project) => navigate(`/studio/${project.id}${isImport ? '?import=1' : ''}`) },
    )
  }

  return (
    <Modal
      open={kind !== null}
      onClose={onClose}
      wide
      title={copy ? `New ${copy.noun} project` : ''}
      description="Name the workspace and choose a starting design. Everything stays editable."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={submit} disabled={create.isPending || !chosen}>
            {create.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}
            {chosen === IMPORT ? 'Create and import' : 'Create project'}
          </Button>
        </>
      }
    >
      <form
        className="grid gap-5"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <div className="grid gap-2">
          <label htmlFor="project-name" className="text-sm font-medium">
            Project name
          </label>
          <Input
            id="project-name"
            data-autofocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={copy?.examples[0]}
            className="h-10 text-base"
            maxLength={160}
          />
          <div className="flex flex-wrap gap-1.5">
            {copy?.examples.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => setName(example)}
                className="rounded-full border px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:bg-primary/5 hover:text-foreground"
              >
                {example}
              </button>
            ))}
          </div>
        </div>

        <fieldset className="grid gap-2">
          <legend className="mb-2 text-sm font-medium">Start from</legend>
          <ErrorAlert error={meta.error} fallback="Could not load the templates." />
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            {starters.map((s) => (
              <button
                key={s.key}
                type="button"
                onClick={() => setStarter(s.key)}
                aria-pressed={chosen === s.key}
                className={cn(
                  'group flex flex-col overflow-hidden rounded-xl border bg-card text-left transition-all hover:-translate-y-0.5 hover:shadow-md',
                  chosen === s.key ? 'border-primary ring-2 ring-primary/30' : 'hover:border-primary/30',
                )}
              >
                <div className="flex h-36 items-center justify-center bg-[radial-gradient(circle_at_30%_20%,#eef2ff,transparent_60%),linear-gradient(#f8fafc,#f1f5f9)] p-3">
                  <div className="overflow-hidden rounded-md shadow-sm ring-1 ring-black/5">
                    <TemplateThumbnail
                      template={s.template}
                      width={Math.min(150, (120 * s.template.page.width) / s.template.page.height)}
                    />
                  </div>
                </div>
                <div className="p-2.5">
                  <div className="truncate text-sm font-medium">{s.name}</div>
                  <div className="line-clamp-2 text-xs text-muted-foreground">{s.description}</div>
                </div>
              </button>
            ))}
            <button
              type="button"
              onClick={() => setStarter(IMPORT)}
              aria-pressed={chosen === IMPORT}
              className={cn(
                'flex flex-col overflow-hidden rounded-xl border border-dashed bg-card text-left transition-all hover:-translate-y-0.5 hover:shadow-md',
                chosen === IMPORT ? 'border-primary ring-2 ring-primary/30' : 'hover:border-primary/40',
              )}
            >
              <div className="flex h-36 flex-col items-center justify-center gap-2 bg-muted/40 text-muted-foreground">
                <FileUp className="size-7" />
                <span className="text-xs">.docx or .pdf</span>
              </div>
              <div className="p-2.5">
                <div className="text-sm font-medium">Import your own</div>
                <div className="text-xs text-muted-foreground">Reuse a design made in Word or as a PDF.</div>
              </div>
            </button>
          </div>
        </fieldset>
        <ErrorAlert error={create.error} fallback="Could not create the project." />
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}
