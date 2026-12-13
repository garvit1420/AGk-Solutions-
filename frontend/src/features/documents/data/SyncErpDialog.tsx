import { useEffect, useMemo, useState } from 'react'
import { ArrowRight, CheckCircle2, DatabaseBackup, Loader2 } from 'lucide-react'

import { ErrorAlert, Select } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/overlay'

import type { ErpSyncResult } from '../api'
import { syncToErp } from '../api'
import type { DataSource, Project, StudioMeta } from '../types'

type Target = 'students' | 'subject_marks'

interface FieldSpec {
  key: string
  label: string
  required?: boolean
  aliases: string[]
}

const TARGET_FIELDS: Record<Target, FieldSpec[]> = {
  subject_marks: [
    { key: 'admission_no', label: 'Admission No (match key)', required: true, aliases: ['admissionno', 'admission_no', 'admno', 'admission'] },
    { key: 'subject', label: 'Subject (match key)', required: true, aliases: ['subject', 'subjectname'] },
    { key: 'marks_obtained', label: 'Marks obtained', required: true, aliases: ['marksobtained', 'marks', 'obtained', 'score'] },
    { key: 'marks_max', label: 'Maximum marks', aliases: ['marksmax', 'maxmarks', 'maximum', 'max'] },
    { key: 'grade', label: 'Grade', aliases: ['grade'] },
  ],
  students: [
    { key: 'admission_no', label: 'Admission No (match key)', required: true, aliases: ['admissionno', 'admission_no', 'admno', 'admission'] },
    { key: 'first_name', label: 'First name', aliases: ['firstname', 'first_name'] },
    { key: 'last_name', label: 'Last name', aliases: ['lastname', 'last_name'] },
    { key: 'roll_number', label: 'Roll No', aliases: ['rollno', 'rollnumber', 'roll'] },
    { key: 'date_of_birth', label: 'Date of birth', aliases: ['dateofbirth', 'dob', 'birthdate'] },
    { key: 'gender', label: 'Gender', aliases: ['gender', 'sex'] },
    { key: 'guardian_name', label: 'Guardian name', aliases: ['guardianname', 'guardian', 'parentname', 'fathersname'] },
    { key: 'guardian_phone', label: 'Guardian phone', aliases: ['guardianphone', 'phone', 'mobile', 'contact'] },
    { key: 'guardian_email', label: 'Guardian email', aliases: ['guardianemail', 'email'] },
  ],
}

function autoMap(source: DataSource | undefined, target: Target): Record<string, string> {
  if (!source) return {}
  const cols = source.columns
  const out: Record<string, string> = {}
  for (const field of TARGET_FIELDS[target]) {
    const match = cols.find((c) => {
      const k = c.key.toLowerCase().replace(/[^a-z0-9]/g, '')
      const l = c.label.toLowerCase().replace(/[^a-z0-9]/g, '')
      return field.aliases.includes(k) || field.aliases.includes(l)
    })
    if (match) out[field.key] = match.key
  }
  return out
}

export function SyncErpDialog({
  project,
  meta,
  onProject,
  onClose,
  notify,
}: {
  project: Project
  meta: StudioMeta
  onProject: (p: Project) => void
  onClose: () => void
  notify: (text: string) => void
}) {
  const uploadSources = useMemo(
    () => project.sources.filter((s) => s.status === 'ready' && (s.kind === 'spreadsheet' || s.kind === 'document')),
    [project.sources],
  )
  const [sourceId, setSourceId] = useState<number>(() => uploadSources[0]?.id ?? 0)
  const [target, setTarget] = useState<Target>('subject_marks')
  const [termId, setTermId] = useState<string>(String(meta.terms[0]?.id ?? ''))
  const [mapping, setMapping] = useState<Record<string, string>>(() => autoMap(uploadSources[0], 'subject_marks'))
  const [preview, setPreview] = useState<ErpSyncResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const source = uploadSources.find((s) => s.id === sourceId)
  const fields = TARGET_FIELDS[target]

  useEffect(() => {
    setMapping(autoMap(source, target))
    setPreview(null)
    setError(null)
  }, [sourceId, target]) // eslint-disable-line react-hooks/exhaustive-deps

  const requiredMet = fields.filter((f) => f.required).every((f) => Boolean(mapping[f.key]))
  const canRun = Boolean(source) && requiredMet && (target !== 'subject_marks' || Boolean(termId))

  async function run(dryRun: boolean) {
    if (!source) return
    setBusy(true)
    setError(null)
    try {
      const res = await syncToErp(project.id, {
        source_id: source.id,
        target,
        mapping,
        term_id: target === 'subject_marks' && termId ? Number(termId) : null,
        dry_run: dryRun,
      })
      if (dryRun) {
        setPreview(res)
      } else {
        onProject(res.project)
        const parts = [`Updated ${res.updated}`, res.created ? `added ${res.created}` : null, res.skipped ? `skipped ${res.skipped}` : null].filter(Boolean)
        notify(`Synced to ERP: ${parts.join(', ')}.`)
        onClose()
      }
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Sync uploaded data to ERP"
      description="Safely update or add matching records in the school ERP without deleting or overwriting existing records with blank values."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="outline" disabled={busy || !canRun} onClick={() => void run(true)}>
            {busy && !preview ? <Loader2 className="animate-spin" /> : null} Preview changes
          </Button>
          <Button disabled={busy || !canRun} onClick={() => void run(false)}>
            {busy && preview ? <Loader2 className="animate-spin" /> : <DatabaseBackup />} Apply to ERP
          </Button>
        </>
      }
    >
      {uploadSources.length === 0 ? (
        <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
          Upload an Excel or CSV file first to sync its records into the ERP.
        </p>
      ) : (
        <div className="grid gap-4">
          {error ? <ErrorAlert error={error} /> : null}

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="grid gap-1 text-sm">
              <span className="text-xs font-medium text-muted-foreground">Uploaded source</span>
              <Select value={sourceId} onChange={(e) => setSourceId(Number(e.target.value))}>
                {uploadSources.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.record_count} rows)
                  </option>
                ))}
              </Select>
            </label>
            <label className="grid gap-1 text-sm">
              <span className="text-xs font-medium text-muted-foreground">ERP target</span>
              <Select value={target} onChange={(e) => setTarget(e.target.value as Target)}>
                <option value="subject_marks">Subject-wise marks</option>
                <option value="students">Student details</option>
              </Select>
            </label>
          </div>

          {target === 'subject_marks' && (
            <label className="grid gap-1 text-sm">
              <span className="text-xs font-medium text-muted-foreground">Term</span>
              <Select value={termId} onChange={(e) => { setTermId(e.target.value); setPreview(null) }}>
                {meta.terms.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.scheme})
                  </option>
                ))}
              </Select>
            </label>
          )}

          {source && (
            <div className="grid gap-2">
              <span className="text-xs font-medium text-muted-foreground">Column mapping</span>
              <div className="grid max-h-48 gap-1.5 overflow-y-auto rounded-xl border p-2.5">
                {fields.map((f) => (
                  <div key={f.key} className="grid grid-cols-[1fr_1fr] items-center gap-2 text-xs">
                    <span className="truncate font-medium">
                      {f.label}
                      {f.required && <span className="ml-0.5 text-amber-600">*</span>}
                    </span>
                    <Select
                      value={mapping[f.key] ?? ''}
                      onChange={(e) => {
                        const val = e.target.value
                        setMapping((m) => ({ ...m, [f.key]: val }))
                        setPreview(null)
                      }}
                      className="h-7 text-xs"
                    >
                      <option value="">— Skip —</option>
                      {source.columns.map((c) => (
                        <option key={c.key} value={c.key}>
                          {c.label}
                        </option>
                      ))}
                    </Select>
                  </div>
                ))}
              </div>
            </div>
          )}

          {preview && (
            <div className="grid gap-2 rounded-xl border bg-muted/30 p-3 text-xs">
              <div className="flex flex-wrap items-center gap-3 font-medium">
                <span className="flex items-center gap-1 text-emerald-700">
                  <CheckCircle2 className="size-3.5" /> {preview.updated} to update
                </span>
                {preview.created > 0 && <span className="text-sky-700">{preview.created} to add</span>}
                <span className="text-muted-foreground">{preview.unchanged} unchanged</span>
                {preview.skipped > 0 && <span className="text-amber-700">{preview.skipped} skipped</span>}
              </div>

              {preview.changes.length > 0 && (
                <div className="max-h-32 overflow-y-auto rounded-lg border bg-background">
                  <table className="w-full text-left text-[11px]">
                    <thead className="border-b bg-muted/50 text-muted-foreground">
                      <tr>
                        <th className="px-2 py-1">Record</th>
                        <th className="px-2 py-1">Field</th>
                        <th className="px-2 py-1">Change</th>
                      </tr>
                    </thead>
                    <tbody>
                      {preview.changes.map((c, i) => (
                        <tr key={i} className="border-b last:border-0">
                          <td className="px-2 py-1 font-medium">{c.id}</td>
                          <td className="px-2 py-1 text-muted-foreground">{c.field}</td>
                          <td className="flex items-center gap-1 px-2 py-1">
                            <span className="text-muted-foreground">{c.before}</span>
                            <ArrowRight className="size-3 shrink-0 text-muted-foreground" />
                            <span className="font-medium text-emerald-700">{c.after}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {preview.warnings.length > 0 && (
                <ul className="grid gap-0.5 text-[11px] text-amber-800">
                  {preview.warnings.map((w, i) => (
                    <li key={i}>• {w}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </Modal>
  )
}
