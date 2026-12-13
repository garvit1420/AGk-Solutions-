import { FileText } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { formatDateTime } from '@/lib/format'
import type { QueryDetail, QueryStatus } from '@/types/portal'

const VARIANT: Record<QueryStatus, 'default' | 'secondary' | 'destructive' | 'outline'> = {
  submitted: 'outline',
  under_review: 'default',
  resolved: 'secondary',
  rejected: 'destructive',
  withdrawn: 'outline',
}

const STEP: Record<QueryStatus, string> = {
  submitted: 'Submitted',
  under_review: 'Under review',
  resolved: 'Resolved',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
}

export function QueryStatusBadge({ status }: { status: QueryStatus }) {
  return <Badge variant={VARIANT[status]}>{STEP[status]}</Badge>
}

export function Timeline({ events }: { events: QueryDetail['events'] }) {
  return (
    <ol className="grid gap-3 border-l pl-4">
      {events.map((e) => (
        <li key={`${e.to}-${e.at}`} className="relative text-sm">
          <span className="absolute top-1.5 -left-5 size-2 rounded-full bg-primary" aria-hidden />
          <div className="font-medium">{STEP[e.to]}</div>
          <div className="text-xs text-muted-foreground">
            {formatDateTime(e.at)} · {e.by}
          </div>
          {e.remark && <p className="mt-1">{e.remark}</p>}
        </li>
      ))}
    </ol>
  )
}

export function Proofs({ proofs, base }: { proofs: QueryDetail['proofs']; base: string }) {
  if (proofs.length === 0) return null
  return (
    <ul className="flex flex-wrap gap-3">
      {proofs.map((proof) => (
        <li key={proof.id}>
          <a
            href={`/api${base}/proofs/${proof.id}/`}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm hover:bg-muted/50"
          >
            <FileText className="size-4 text-muted-foreground" aria-hidden />
            <span className="max-w-48 truncate">{proof.name}</span>
          </a>
        </li>
      ))}
    </ul>
  )
}
