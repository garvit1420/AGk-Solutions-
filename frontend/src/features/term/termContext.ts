import { createContext, use } from 'react'

import type { Term } from '@/types/api'

export interface TermState {
  termId: number
  term: Term
  terms: Term[]
  setTermId: (id: number) => void
}

export const TermContext = createContext<TermState | null>(null)

/** The term every screen is working on. Only use beneath <TermProvider>. */
export function useTerm(): TermState {
  const state = use(TermContext)
  if (!state) throw new Error('useTerm must be used inside <TermProvider>.')
  return state
}
