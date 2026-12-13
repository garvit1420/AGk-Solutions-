import { type ReactNode, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router'

import { FullPageMessage, FullPageSpinner } from '@/components/FullPage'
import { useCurrentUser } from '@/features/auth/currentUser'
import { apiFetch } from '@/lib/api'
import type { TermList } from '@/types/api'
import { TermContext } from './termContext'

export function TermProvider({ children }: { children: ReactNode }) {
  const terms = useQuery({
    queryKey: ['terms'],
    queryFn: ({ signal }) => apiFetch<TermList>('/terms/', { signal }),
    staleTime: 5 * 60_000,
  })
  const [chosen, setChosen] = useState<number | null>(null)
  const user = useCurrentUser()
  const navigate = useNavigate()

  if (terms.isPending) return <FullPageSpinner />
  if (terms.isError) {
    return (
      <FullPageMessage
        title="Could not load terms"
        description="Check that the backend is running."
        actionLabel="Retry"
        onAction={() => void terms.refetch()}
      />
    )
  }

  const list = terms.data.results
  const termId = chosen ?? terms.data.default ?? list[0]?.id
  const term = list.find((t) => t.id === termId)
  if (!term) {
    return (
      <FullPageMessage
        title="No exam terms set up"
        description={
          user.role === 'principal' || user.role === 'admin'
            ? 'Finish the college setup (subjects, exam structure and papers) to start using the portal.'
            : 'The college setup is not finished yet. Please ask the principal to finish it.'
        }
        actionLabel={user.role === 'principal' || user.role === 'admin' ? 'Open college setup' : undefined}
        onAction={() => navigate('/setup')}
      />
    )
  }

  return (
    <TermContext value={{ termId: term.id, term, terms: list, setTermId: setChosen }}>
      {children}
    </TermContext>
  )
}
