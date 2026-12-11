import { Navigate, Outlet } from 'react-router'

import { useCurrentUser } from './currentUser'

/** Parents have their own portal; the staff screens are not for them. */
export function StaffOnly() {
  const user = useCurrentUser()
  if (user.role === 'parent' || user.role === 'student') return <Navigate to="/parent" replace />
  return <Outlet />
}

export function ParentOnly() {
  const user = useCurrentUser()
  if (user.role !== 'parent' && user.role !== 'student') return <Navigate to="/" replace />
  return <Outlet />
}

/** School setup is for the principal and administrators only. */
export function ConfigureOnly() {
  const user = useCurrentUser()
  if (user.role !== 'principal' && user.role !== 'admin') return <Navigate to="/" replace />
  return <Outlet />
}
