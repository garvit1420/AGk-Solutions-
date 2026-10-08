import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch, readCookie } from '@/lib/api'
import type { Session } from '@/types/api'

export const sessionKey = ['session'] as const

export function useSession() {
  return useQuery({
    queryKey: sessionKey,
    queryFn: ({ signal }) => apiFetch<Session>('/auth/session/', { signal }),
    staleTime: 5 * 60_000,
    retry: false,
  })
}

interface Credentials {
  username: string
  password: string
}

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (credentials: Credentials) => {
      // The login POST must carry a CSRF token. The session endpoint sets the
      // cookie, so fetch it first if this is a fresh browser.
      if (!readCookie('csrftoken')) await apiFetch<Session>('/auth/session/')
      return apiFetch<Session>('/auth/login/', { method: 'POST', body: credentials })
    },
    onSuccess: (session) => {
      queryClient.clear()
      queryClient.setQueryData(sessionKey, session)
    },
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<Session>('/auth/logout/', { method: 'POST' }),
    onSettled: () => {
      // School computers are shared. Dropping every cached response means the
      // next person to sign in cannot see anything the last one loaded.
      queryClient.clear()
      queryClient.setQueryData<Session>(sessionKey, { authenticated: false })
    },
  })
}
