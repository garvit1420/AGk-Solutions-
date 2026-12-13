import { Navigate, Outlet, useLocation } from 'react-router'

import { FullPageMessage, FullPageSpinner } from '@/components/FullPage'
import { CurrentUserContext } from './currentUser'
import { useSession } from './session'

export function RequireAuth() {
  const { data, isPending, isError, refetch } = useSession()
  const location = useLocation()

  if (isPending) return <FullPageSpinner />

  if (isError) {
    return (
      <FullPageMessage
        title="Cannot reach the server"
        description="Check that the backend is running, then try again."
        actionLabel="Retry"
        onAction={() => void refetch()}
      />
    )
  }

  if (!data.authenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  }

  if (!data.user.school) {
    return (
      <FullPageMessage
        title="No college linked"
        description="This account is not attached to a college. Platform administrators should use the Django admin."
      />
    )
  }

  if (data.user.role !== 'student' && data.user.must_change_password && location.pathname !== '/change-password') {
    return <Navigate to="/change-password" replace />
  }

  return (
    <CurrentUserContext value={data.user}>
      <Outlet />
    </CurrentUserContext>
  )
}
