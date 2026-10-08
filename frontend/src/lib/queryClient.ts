import { QueryCache, QueryClient } from '@tanstack/react-query'

import { sessionKey } from '@/features/auth/session'
import { ApiError } from './api'

export const queryClient: QueryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error) => {
      // A 401/403 from any request may mean the session expired. Re-checking
      // the session lets <RequireAuth> send the user back to the login page.
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        void queryClient.invalidateQueries({ queryKey: sessionKey })
      }
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // Client errors will not fix themselves on retry; only retry server
      // and network failures.
      retry: (failureCount, error) => {
        if (error instanceof ApiError && error.status < 500) return false
        return failureCount < 2
      },
    },
  },
})
