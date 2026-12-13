import { useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { FileText, FileUp, Loader2, ScanLine, Shapes } from 'lucide-react'

import { ErrorAlert } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/overlay'
import { cn } from '@/lib/utils'

import { applyStarter, importTemplate } from '../api'
import { TemplateThumbnail } from '../render/DocumentPage'
import type { Project, StudioMeta } from '../types'

type Tab = 'starters' | 'import'

/**
 * Replaces the design: a starter template, or an imported Word or PDF file.
 * Sources, links and computed fields stay; only the page and its elements change.
 */
export function TemplateDialog({
  project,
  meta,
  initialTab,
  onClose,
  onApplied,
  beforeApply,
}: {
  project: Project
  meta: StudioMeta
  initialTab: Tab
  onClose: () => void
  onApplied: (project: Project, notes: string[]) => void
  beforeApply: () => Promise<void>
}) {
  const [tab, setTab] = useState<Tab>(initialTab)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [file, setFile] = useState<File | null>(null)
  const [mode, setMode] = useState<'editable' | 'appearance'>('editable')
  const input = useRef<HTMLInputElement>(null)
  const starters = [...meta.starters].sort((a, b) => Number(b.kind === project.kind) - Number(a.kind === project.kind))
  const isDocx = file?.name.toLowerCase().endsWith('.docx')
  const hasDesign = project.template.elements.length > 0 || Boolean(project.template.back)

  async function pick(key: string) {
    setBusy(key)
    setError(null)
    try {
      await beforeApply()
      onApplied(await applyStarter(project.id, key), [])
    } catch (e) {
      setError(e)
    } finally {
      setBusy(null)
    }
  }

  async function runImport() {
    if (!file) return
    setBusy('import')
    setError(null)
    try {
      await beforeApply()
      const result = await importTemplate(project.id, file, isDocx ? mode : 'appearance')
      onApplied(result, result.import_notes ?? [])
    } catch (e) {
      setError(e)
    } finally {
      setBusy(null)
    }
  }

  return (
    <Modal
      open
      wide
      onClose={onClose}
      title="Choose the design"
      description={
        hasDesign
          ? 'This replaces the current design. Your information, links and computed fields stay; reconnect fields on the new design.'
          : 'Start from a ready design or bring the format your institution already uses.'
      }
    >
      <div className="mb-4 inline-flex rounded-xl bg-muted p-1" role="tablist">
        {(
          [
            ['starters', 'Templates', Shapes],
            ['import', 'Import Word or PDF', FileUp],
          ] as const
        ).map(([value, label, Icon]) => (
          <button
            key={value}
            role="tab"
            aria-selected={tab === value}
            onClick={() => setTab(value)}
            className={cn(
              'flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium',
              tab === value ? 'bg-background shadow-sm' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            <Icon className="size-4" /> {label}
          </button>
        ))}
      </div>
      {error ? <div className="mb-3"><ErrorAlert error={error} /></div> : null}

      {tab === 'starters' ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {starters.map((s) => (
            <button
              key={s.key}
              type="button"
              disabled={busy !== null}
              onClick={() => void pick(s.key)}
              className="group relative flex flex-col overflow-hidden rounded-xl border text-left transition-all hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md disabled:opacity-60"
            >
              <div className="flex h-36 items-center justify-center bg-gradient-to-br from-slate-50 to-indigo-50/60 p-3">
                <TemplateThumbnail template={s.template} width={s.template.page.width > s.template.page.height ? 150 : 90} className="shadow-md ring-1 ring-black/5" />
              </div>
              <div className="p-2.5">
                <p className="text-sm font-medium">{s.name}</p>
                <p className="line-clamp-2 text-xs text-muted-foreground">{s.description}</p>
              </div>
              {busy === s.key && (
                <div className="absolute inset-0 flex items-center justify-center bg-background/60">
                  <Loader2 className="size-5 animate-spin text-primary" />
                </div>
              )}
            </button>
          ))}
        </div>
      ) : (
        <div className="grid gap-4">
          <button
            type="button"
            onClick={() => input.current?.click()}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              const f = e.dataTransfer.files[0]
              if (f) setFile(f)
            }}
            className="flex flex-col items-center gap-2 rounded-2xl border-2 border-dashed bg-muted/30 px-6 py-8 text-center transition-colors hover:border-primary/40 hover:bg-primary/5"
          >
            <FileText className="size-8 text-primary" />
            <span className="text-sm font-medium">{file ? file.name : 'Choose or drop a .docx or .pdf file'}</span>
            <span className="text-xs text-muted-foreground">An admit card, report card or ID card your institution already designed. Up to 15 MB.</span>
          </button>
          <input
            ref={input}
            type="file"
            accept=".docx,.pdf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            className="hidden"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null)
              e.target.value = ''
            }}
          />
          {file && isDocx && (
            <div className="grid gap-2 sm:grid-cols-2">
              <ModeCard
                active={mode === 'editable'}
                onClick={() => setMode('editable')}
                icon={<Shapes className="size-5" />}
                title="Editable elements"
                text="Paragraphs, tables, images and «merge fields» become elements you can move and connect. Complex layouts may need tidying."
              />
              <ModeCard
                active={mode === 'appearance'}
                disabled={!meta.capabilities.docx_appearance}
                onClick={() => setMode('appearance')}
                icon={<ScanLine className="size-5" />}
                title="Exact appearance"
                text={
                  meta.capabilities.docx_appearance
                    ? 'The page is kept as it looks in Word. Click its detected text to turn it into fields.'
                    : 'Needs LibreOffice on the server, which is not installed. Save the file as PDF and import that instead.'
                }
              />
            </div>
          )}
          {file && !isDocx && (
            <p className="rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-900">
              The first page is kept exactly as it looks. Its text is detected so you can click a word or line and turn it into a field, or draw fields on top.
            </p>
          )}
          <div className="flex justify-end">
            <Button disabled={!file || busy !== null} onClick={() => void runImport()}>
              {busy === 'import' ? <Loader2 className="animate-spin" /> : <FileUp />} Import design
            </Button>
          </div>
        </div>
      )}
    </Modal>
  )
}

function ModeCard({ active, onClick, icon, title, text, disabled }: { active: boolean; onClick: () => void; icon: ReactNode; title: string; text: string; disabled?: boolean }) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        'flex gap-3 rounded-xl border p-3 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60',
        active ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'hover:bg-muted/50',
      )}
    >
      <span className="text-primary">{icon}</span>
      <span>
        <span className="block text-sm font-medium">{title}</span>
        <span className="block text-xs text-muted-foreground">{text}</span>
      </span>
    </button>
  )
}
