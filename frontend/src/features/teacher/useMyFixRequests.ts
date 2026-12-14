import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api'
import type { MyFixRequest } from '@/types/api'

export function useMyFixRequests() {
  return useQuery({
    queryKey: ['my-fix-requests'],
    queryFn: ({ signal }) =>
      apiFetch<{ open: number; results: MyFixRequest[] }>('/fix-requests/mine/', { signal }),
    refetchInterval: 30_000,
  })
}
