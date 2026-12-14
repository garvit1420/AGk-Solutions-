import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell } from 'lucide-react'
import { Link } from 'react-router'

import { Button } from '@/components/ui/button'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type { FixRequest } from '@/types/api'

/** The principal's notifications: what teachers have fixed. */
export function FixUpdatesBell() {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const updates = useQuery({
    queryKey: ['fix-request-updates'],
    queryFn: ({ signal }) =>
      apiFetch<{ unseen: number; results: FixRequest[] }>('/fix-requests/updates/', { signal }),
    refetchInterval: 30_000,
  })
  const seen = useMutation({
    mutationFn: () => apiFetch('/fix-requests/updates/', { method: 'POST' }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['fix-request-updates'] }),
  })
  const unseen = updates.data?.unseen ?? 0

  // Read on closing, so the new ones stay highlighted while the list is open.
  function toggle() {
    if (open && unseen) seen.mutate()
    setOpen(!open)
  }

  return (
    <div className="relative">
      <Button
        variant="ghost"
        size="icon"
        aria-label={unseen ? `${unseen} new notifications` : 'Notifications'}
        aria-expanded={open}
        onClick={toggle}
      >
        <Bell aria-hidden />
        {unseen > 0 && (
          <span className="absolute top-0 right-0 rounded-full bg-red-600 px-1.5 text-micro font-semibold text-white tabular-nums">
            {unseen}
          </span>
        )}
      </Button>
      {open && (
        <div className="absolute right-0 z-30 mt-2 w-80 rounded-lg border bg-background p-2 shadow-lg">
          {!updates.data?.results.length && (
            <p className="p-2 text-sm text-muted-foreground">No updates from teachers yet.</p>
          )}
          {updates.data?.results.map((r) => (
            <Link
              key={r.id}
              to="/validation"
              onClick={toggle}
              className={`block rounded-md p-2 text-sm hover:bg-muted ${r.unseen ? 'bg-muted/60' : ''}`}
            >
              <span className="font-medium">{r.teacher}</span> fixed {r.fixed} of {r.asked} blockers
              <span className="block text-xs text-muted-foreground">
                {r.term} · {r.remaining ? `${r.remaining} left` : 'all done'}
                {r.responded_at && ` · ${formatDateTime(r.responded_at)}`}
              </span>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}
