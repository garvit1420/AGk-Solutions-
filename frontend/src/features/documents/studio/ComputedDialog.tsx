import { useState } from 'react'
import { Plus, Trash2, X } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/overlay'

import type { FieldOption } from '../fields'
import { OP_LABELS } from '../fields'
import type { ComputedField, ComputedOp, Project } from '../types'
import { FieldPicker, NumberField, Row, SelectField, TextField } from './controls'
import { newId } from './useEditor'

const OP_HELP: Record<ComputedOp, string> = {
  sum: 'Adds the chosen values. “AB” (absent) counts as zero, as in the college’s result computation.',
  average: 'The mean of the chosen values.',
  percent: 'The value as a percentage of a maximum, e.g. total out of 500.',
  grade: 'A grade from a percentage, using the college’s grade scale or your own bands.',
  result: 'PASS when every chosen mark reaches the pass percentage, otherwise FAIL.',
  concat: 'Joins text, e.g. first and last name.',
  count: 'How many related records a document has, e.g. subjects taken.',
  rank: 'Position among all documents in the batch, highest first.',
}

const MULTI: ComputedOp[] = ['sum', 'average', 'result', 'concat']

export function ComputedDialog({
  project,
  fields,
  initial,
  onClose,
  onSave,
  onDelete,
}: {
  project: Project
  fields: FieldOption[]
  initial: ComputedField | null
  onClose: () => void
  onSave: (field: ComputedField) => void
  onDelete?: () => void
}) {
  const [draft, setDraft] = useState<ComputedField>(
    initial ?? { id: newId('c'), label: '', op: 'sum', inputs: [''], params: {} },
  )
  const [customBands, setCustomBands] = useState(Boolean(initial?.params.bands?.length))
  const multi = MULTI.includes(draft.op)
  const set = (patch: Partial<ComputedField>) => setDraft((d) => ({ ...d, ...patch }))
  const setParam = (patch: Partial<ComputedField['params']>) => setDraft((d) => ({ ...d, params: { ...d.params, ...patch } }))
  // A field may not depend on itself.
  const usable = fields.filter((f) => f.ref !== `calc.${draft.id}` && f.kind !== 'image')
  const collections = project.sources.filter((s) => fields.some((f) => f.groupId === String(s.id) && f.collection))
  const inputs = draft.op === 'count' ? [] : draft.inputs.length ? draft.inputs : ['']
  const valid = draft.op === 'count' ? Boolean(draft.params.source) : inputs.every(Boolean)

  return (
    <Modal
      open
      onClose={onClose}
      title={initial ? 'Edit computed field' : 'New computed field'}
      description="Computed from other information each time documents are generated. Missing inputs leave it empty rather than guessing."
      footer={
        <>
          {onDelete && (
            <Button variant="destructive" className="mr-auto" onClick={onDelete}>
              <Trash2 /> Delete
            </Button>
          )}
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={!valid}
            onClick={() =>
              onSave({
                ...draft,
                label: draft.label.trim() || OP_LABELS[draft.op],
                inputs: draft.op === 'count' ? [] : inputs.filter(Boolean),
                params: customBands || draft.op !== 'grade' ? draft.params : { ...draft.params, bands: undefined },
              })
            }
          >
            Save field
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <Row label="Name">
          <TextField value={draft.label} onChange={(label) => set({ label })} placeholder={OP_LABELS[draft.op]} label="Name" />
        </Row>
        <Row label="Computation">
          <SelectField
            value={draft.op}
            onChange={(op) => set({ op, inputs: MULTI.includes(op) ? draft.inputs : draft.inputs.slice(0, 1) })}
            options={(Object.keys(OP_LABELS) as ComputedOp[]).map((value) => ({ value, label: OP_LABELS[value] }))}
            label="Computation"
          />
        </Row>
        <p className="rounded-lg bg-muted/60 px-3 py-2 text-xs text-muted-foreground">{OP_HELP[draft.op]}</p>

        {draft.op === 'count' ? (
          <Row label="Records of">
            <SelectField
              value={String(draft.params.source ?? '')}
              onChange={(source) => setParam({ source })}
              options={[{ value: '', label: 'Choose a source' }, ...collections.map((s) => ({ value: String(s.id), label: s.name }))]}
              label="Source"
            />
          </Row>
        ) : (
          <div className="grid gap-1.5">
            <span className="text-xs text-muted-foreground">{multi ? 'Values' : draft.op === 'rank' ? 'Rank by' : 'Value'}</span>
            {inputs.map((ref, i) => (
              <div key={i} className="flex items-center gap-1.5">
                <div className="min-w-0 flex-1">
                  <FieldPicker
                    label={`Value ${i + 1}`}
                    value={ref || null}
                    options={usable}
                    allowClear={false}
                    onChange={(next) => set({ inputs: inputs.map((x, j) => (j === i ? (next ?? '') : x)) })}
                  />
                </div>
                {multi && inputs.length > 1 && (
                  <button type="button" aria-label="Remove value" onClick={() => set({ inputs: inputs.filter((_, j) => j !== i) })} className="rounded p-1 text-muted-foreground hover:bg-muted">
                    <X className="size-4" />
                  </button>
                )}
              </div>
            ))}
            {multi && (
              <Button variant="outline" size="sm" className="w-max" onClick={() => set({ inputs: [...inputs, ''] })}>
                <Plus /> Add value
              </Button>
            )}
          </div>
        )}

        {(draft.op === 'percent' || draft.op === 'grade' || draft.op === 'result') && (
          <Row label={draft.op === 'result' ? 'Out of (each)' : 'Out of'} hint="The maximum marks. Leave empty for a grade from a percentage.">
            <NumberField label="Maximum" value={draft.params.max === undefined || draft.params.max === '' ? undefined : Number(draft.params.max)} onChange={(max) => setParam({ max })} step={1} min={0} />
          </Row>
        )}
        {draft.op === 'result' && (
          <>
            <Row label="Pass mark">
              <NumberField label="Pass percentage" value={draft.params.pass_percent ?? 33} onChange={(pass_percent) => setParam({ pass_percent })} step={1} min={0} max={100} suffix="%" />
            </Row>
            <Row label="Wording">
              <div className="flex gap-1.5">
                <TextField label="Pass text" value={draft.params.pass_text ?? 'PASS'} onChange={(pass_text) => setParam({ pass_text })} />
                <TextField label="Fail text" value={draft.params.fail_text ?? 'FAIL'} onChange={(fail_text) => setParam({ fail_text })} />
              </div>
            </Row>
          </>
        )}
        {(draft.op === 'percent' || draft.op === 'average') && (
          <Row label="Decimals">
            <NumberField label="Decimals" value={draft.params.decimals ?? 2} onChange={(decimals) => setParam({ decimals })} step={1} min={0} max={4} />
          </Row>
        )}
        {draft.op === 'concat' && (
          <Row label="Separator">
            <TextField label="Separator" value={draft.params.separator ?? ' '} onChange={(separator) => setParam({ separator })} />
          </Row>
        )}
        {draft.op === 'grade' && (
          <div className="grid gap-2 rounded-lg border p-3">
            <label className="flex items-center gap-2 text-sm">
              <input type="radio" checked={!customBands} onChange={() => setCustomBands(false)} /> The college’s grade scale (from College setup)
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                checked={customBands}
                onChange={() => {
                  setCustomBands(true)
                  if (!draft.params.bands?.length)
                    setParam({ bands: [{ min: 90, grade: 'A' }, { min: 75, grade: 'B' }, { min: 60, grade: 'C' }, { min: 33, grade: 'D' }, { min: 0, grade: 'E' }] })
                }}
              />
              Custom bands
            </label>
            {customBands && (
              <div className="grid gap-1.5 pl-6">
                {(draft.params.bands ?? []).map((band, i) => (
                  <div key={i} className="flex items-center gap-1.5 text-xs">
                    <span className="text-muted-foreground">From</span>
                    <div className="w-20">
                      <NumberField label="Minimum percent" value={band.min} step={1} min={0} max={100} suffix="%" onChange={(min) => setParam({ bands: draft.params.bands!.map((b, j) => (j === i ? { ...b, min } : b)) })} />
                    </div>
                    <span className="text-muted-foreground">grade</span>
                    <div className="w-16">
                      <TextField label="Grade" value={band.grade} onChange={(grade) => setParam({ bands: draft.params.bands!.map((b, j) => (j === i ? { ...b, grade } : b)) })} />
                    </div>
                    <button type="button" aria-label="Remove band" className="rounded p-1 text-muted-foreground hover:bg-muted" onClick={() => setParam({ bands: draft.params.bands!.filter((_, j) => j !== i) })}>
                      <X className="size-3.5" />
                    </button>
                  </div>
                ))}
                <Button variant="ghost" size="xs" className="w-max" onClick={() => setParam({ bands: [...(draft.params.bands ?? []), { min: 0, grade: '' }] })}>
                  <Plus /> Add band
                </Button>
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  )
}
