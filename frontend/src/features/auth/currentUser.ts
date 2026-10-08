import { createContext, use } from 'react'

import type { SessionUser } from '@/types/api'

/**
 * Supplied by <RequireAuth> once it has confirmed a session.
 *
 * Components read the user from here rather than from the session query. When
 * the session ends, the guard swaps its children for a redirect in the same
 * render, so nothing beneath it ever sees a missing user mid-transition.
 */
export const CurrentUserContext = createContext<SessionUser | null>(null)

export function useCurrentUser(): SessionUser {
  const user = use(CurrentUserContext)
  if (!user) {
    throw new Error('useCurrentUser must be used inside <RequireAuth>.')
  }
  return user
}
