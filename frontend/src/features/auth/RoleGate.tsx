import { Navigate, Outlet } from 'react-router'

import { useCurrentUser } from './currentUser'
import { homeFor } from './home'

/** The office screens. Students and teachers have their own areas. */
export function StaffOnly() {
  const user = useCurrentUser()
  const home = homeFor(user.role)
  return home === '/' ? <Outlet /> : <Navigate to={home} replace />
}

export function StudentOnly() {
  const user = useCurrentUser()
  return user.role === 'student' ? <Outlet /> : <Navigate to={homeFor(user.role)} replace />
}

export function TeacherOnly() {
  const user = useCurrentUser()
  return user.role === 'teacher' ? <Outlet /> : <Navigate to={homeFor(user.role)} replace />
}

/** College setup is for the principal only. */
export function ConfigureOnly() {
  const user = useCurrentUser()
  if (user.role !== 'principal') return <Navigate to="/" replace />
  return <Outlet />
}
