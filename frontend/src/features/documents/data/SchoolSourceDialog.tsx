import { useState } from 'react'
import { Building2, Loader2 } from 'lucide-react'

import { ErrorAlert, Select } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/overlay'
import { cn } from '@/lib/utils'

import type { StudioMeta } from '../types'

/** Adds information the school system already holds as another source. */
export function SchoolSourceDialog({
  meta,
  onClose,
  onAdd,
}: {
  meta: StudioMeta
  onClose: () => void
  onAdd: (dataset: string, params: Record<string, unknown>) => Promise<void>
}) {
  const [dataset, setDataset] = useState(meta.school_datasets[0]?.key ?? '')
  const [term, setTerm] = useState(String(meta.terms[0]?.id ?? ''))
  const [section, setSection] = useState('')
  const [drafts, setDrafts] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const chosen = meta.school_datasets.find((d) => d.key === dataset)
  const needsTerm = chosen?.needs_term ?? false

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      await onAdd(dataset, {
        ...(needsTerm && term ? { term: Number(term) } : {}),
        ...(section ? { section: Number(section) } : {}),
        ...(drafts ? { include_drafts: true } : {}),
      })
    } catch (e) {
      setError(e)
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Use college records"
      description={`Information already in ${meta.school.name || 'the college system'}. It is copied into this project now; refresh it later to pick up changes.`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={busy || !dataset || (needsTerm && !term)} onClick={() => void submit()}>
            {busy ? <Loader2 className="animate-spin" /> : <Building2 />} Add
          </Button>
        </>
      }
    >
      <div className="grid gap-4">
        {error ? <ErrorAlert error={error} /> : null}
        <div className="grid gap-2" role="radiogroup" aria-label="Records">
          {meta.school_datasets.map((d) => (
            <button
              key={d.key}
              type="button"
              role="radio"
              aria-checked={dataset === d.key}
              onClick={() => setDataset(d.key)}
              className={cn('rounded-xl border px-3 py-2.5 text-left', dataset === d.key ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'hover:bg-muted/50')}
            >
              <span className="block text-sm font-medium">{d.label}</span>
              <span className="block text-xs text-muted-foreground">{d.description}</span>
            </button>
          ))}
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {needsTerm && (
            <label className="grid gap-1 text-sm">
              <span className="font-medium">Exam term</span>
              <Select value={term} onChange={(e) => setTerm(e.target.value)}>
                {meta.terms.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} · {t.scheme}
                  </option>
                ))}
              </Select>
            </label>
          )}
          <label className="grid gap-1 text-sm">
            <span className="font-medium">Semester</span>
            <Select value={section} onChange={(e) => setSection(e.target.value)}>
              <option value="">All sections I can see</option>
              {meta.sections.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </Select>
          </label>
        </div>
        {needsTerm && (
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5" checked={drafts} onChange={(e) => setDrafts(e.target.checked)} />
            <span>
              Include results that are not published yet
              <span className="block text-xs text-muted-foreground">Off by default, so only verified, published results reach documents.</span>
            </span>
          </label>
        )}
      </div>
    </Modal>
  )
}
