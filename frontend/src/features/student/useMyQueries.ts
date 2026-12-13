import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api'
import type { QueryOptions, QueryRow } from '@/types/portal'

export const POLL_MS = 30_000

export function useMyQueries(poll = false) {
  return useQuery({
    queryKey: ['my-queries'],
    queryFn: ({ signal }) =>
      apiFetch<{ results: QueryRow[]; options: QueryOptions }>('/me/queries/', { signal }),
    refetchInterval: poll ? POLL_MS : false,
  })
}
