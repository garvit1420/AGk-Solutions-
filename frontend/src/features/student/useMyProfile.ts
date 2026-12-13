import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api'
import type { Profile } from '@/types/portal'

export function useMyProfile() {
  return useQuery({
    queryKey: ['my-profile'],
    queryFn: ({ signal }) => apiFetch<Profile>('/me/profile/', { signal }),
  })
}
