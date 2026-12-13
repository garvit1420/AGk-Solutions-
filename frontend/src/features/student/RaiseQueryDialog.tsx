import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useNavigate } from 'react-router'

import { ErrorAlert, Select, Textarea } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Dropzone } from '@/components/ui/dropzone'
import { Label } from '@/components/ui/label'
import { apiFetch } from '@/lib/api'
import { formatMoney } from '@/lib/format'
import { openCheckout, type CheckoutOrder } from '@/lib/razorpay'
import type { QueryKind, QueryOptions, QueryRow } from '@/types/portal'

const TITLES: Record<QueryKind, string> = {
  discrepancy: 'Report a discrepancy',
  reevaluation: 'Ask for re-evaluation',
  copy_view: 'Ask to see your answer sheet',
  profile_correction: 'Raise a profile correction',
}

export function RaiseQueryDialog({
  kind,
  options,
  subjectResult,
  onClose,
}: {
  kind: QueryKind
  options: QueryOptions
  subjectResult?: { id: number; subject: string }
  onClose: () => void
}) {
  const categories = Object.entries(options.categories[kind])
  const [category, setCategory] = useState(categories[0]?.[0] ?? '')
  const [description, setDescription] = useState('')
  const [proofs, setProofs] = useState<File[]>([])
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const fee = kind === 'reevaluation' ? options.reevaluation_fee_paise : 0

  const submit = useMutation({
    mutationFn: async () => {
      const body = new FormData()
      body.set('kind', kind)
      body.set('category', category)
      body.set('description', description.trim())
      if (subjectResult) body.set('subject_result_id', String(subjectResult.id))
      for (const file of proofs) body.append('proofs', file)
      const created = await apiFetch<QueryRow & { checkout: CheckoutOrder | null }>('/me/queries/', {
        method: 'POST',
        body,
      })
      if (created.checkout) {
        try {
          const paid = await openCheckout(created.checkout, 'Re-evaluation fee')
          await apiFetch(`/me/queries/${created.id}/verify/`, {
            method: 'POST',
            body: { payment_id: paid.razorpay_payment_id, signature: paid.razorpay_signature },
          })
        } catch {
          // The query is saved; the Queries page offers to pay again.
        }
      }
      return created
    },
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ['my-queries'] })
      void navigate(`/student/queries?open=${created.id}`)
    },
  })

  return (
    <Dialog open onClose={onClose} title={TITLES[kind]} description={subjectResult?.subject}>
      <ErrorAlert error={submit.error} fallback="Could not send your query." />
      <div className="grid gap-1.5">
        <Label htmlFor="query-category">What is wrong?</Label>
        <Select id="query-category" value={category} onChange={(e) => setCategory(e.target.value)}>
          {categories.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="query-description">Explain it in a few lines</Label>
        <Textarea
          id="query-description"
          maxLength={1000}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
      </div>
      <Dropzone
        label="Attach proof (optional)"
        hint="Up to 3 files: PDF, PNG or JPEG, 5 MB each"
        files={proofs}
        onChange={setProofs}
        maxFiles={3}
      />
      {fee > 0 && (
        <p className="text-sm text-muted-foreground">
          A fee of {formatMoney(fee / 100)} is charged. The query reaches the college once it is paid.
        </p>
      )}
      <Button disabled={!description.trim() || submit.isPending} onClick={() => submit.mutate()}>
        {submit.isPending && <Loader2 className="animate-spin" aria-hidden />}
        {fee > 0 ? 'Pay and send' : 'Send'}
      </Button>
    </Dialog>
  )
}
