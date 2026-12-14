import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'

import { ErrorAlert, PageHeader } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { apiFetch } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type { Paginated } from '@/types/api'

const PAGE_SIZE = 50

interface Activity {
  id: number
  at: string
  name: string | null
  username: string | null
  role: string | null
  role_label: string | null
  action: string
  action_label: string
  summary: string
  details: string[]
}

const EMPTY = { from: '', to: '' }

/** Who did what in the college, newest first. */
export function ActivityPage() {
  const [filters, setFilters] = useState(EMPTY)
  const [page, setPage] = useState(1)

  const activity = useQuery({
    queryKey: ['audit', filters, page],
    queryFn: ({ signal }) =>
      apiFetch<Paginated<Activity>>('/audit/', { signal, query: { ...filters, page } }),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  })
  const total = activity.data?.count ?? 0
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))

  function setFilter(key: keyof typeof EMPTY, value: string) {
    setFilters((f) => ({ ...f, [key]: value }))
    setPage(1)
  }

  return (
    <div className="grid gap-4">
      <PageHeader title="Activity history" description="Who did what in the college, newest first." />

      <Card className="py-4">
        <CardContent className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">
            From
            <Input type="date" value={filters.from} onChange={(e) => setFilter('from', e.target.value)} />
          </label>
          <label className="grid gap-1 text-sm">
            To
            <Input type="date" value={filters.to} onChange={(e) => setFilter('to', e.target.value)} />
          </label>
        </CardContent>
      </Card>

      <ErrorAlert error={activity.error} fallback="Could not load the activity history." />
      <Card className="py-0">
        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-44 pl-4">When</TableHead>
                <TableHead>Who</TableHead>
                <TableHead>What</TableHead>
                <TableHead className="pr-4">Details</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {activity.isPending &&
                Array.from({ length: 8 }, (_, i) => (
                  <TableRow key={i}>
                    <TableCell colSpan={4} className="px-4">
                      <Skeleton className="h-5" />
                    </TableCell>
                  </TableRow>
                ))}
              {activity.data?.results.length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="py-10 text-center text-muted-foreground">
                    Nothing matches these filters.
                  </TableCell>
                </TableRow>
              )}
              {activity.data?.results.map((a) => (
                <TableRow key={a.id}>
                  <TableCell className="pl-4 align-top text-xs whitespace-nowrap text-muted-foreground">
                    {formatDateTime(a.at)}
                  </TableCell>
                  <TableCell className="align-top">
                    <div className="font-medium">{a.name ?? 'Not signed in'}</div>
                    <div className="text-xs text-muted-foreground">{a.role_label}</div>
                  </TableCell>
                  <TableCell className="align-top whitespace-nowrap">{a.action_label}</TableCell>
                  <TableCell className="pr-4 align-top text-sm whitespace-normal">
                    {a.summary}
                    {a.details.length > 0 && (
                      <details className="mt-1 text-xs text-muted-foreground">
                        <summary className="cursor-pointer text-primary">
                          Show {a.details.length} mark{a.details.length === 1 ? '' : 's'}
                        </summary>
                        <ul className="mt-1 grid gap-0.5">
                          {a.details.map((line, i) => (
                            <li key={i}>{line}</li>
                          ))}
                        </ul>
                      </details>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {total > PAGE_SIZE && (
        <div className="flex items-center justify-end gap-2 text-sm">
          <span className="text-muted-foreground">
            Page {page} of {pageCount}
          </span>
          <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            <ChevronLeft />
          </Button>
          <Button variant="outline" size="icon-sm" aria-label="Next page" disabled={page >= pageCount} onClick={() => setPage((p) => p + 1)}>
            <ChevronRight />
          </Button>
        </div>
      )}
    </div>
  )
}
