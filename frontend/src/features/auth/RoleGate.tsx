import { Navigate, Outlet } from 'react-router'

import { FullPageMessage } from '@/components/FullPage'
import { useCurrentUser } from './currentUser'
import { homeFor } from './home'
import { useLogout } from './session'

/** The office screens. Students, teachers and parents have their own areas. */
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

export function ParentOnly() {
  const user = useCurrentUser()
  const logout = useLogout()
  // Students pay from their own area; the parent portal is for parent logins.
  if (user.role === 'student' && user.features.fees) return <Navigate to="/student/fees" replace />
  if (user.role !== 'parent') return <Navigate to={homeFor(user.role)} replace />
  // The parent portal is about fees, which are switched off for the college.
  if (!user.features.fees) {
    return (
      <FullPageMessage
        title="Nothing to show here"
        description="Parent accounts have no screens in this college setup. Students sign in with their own login."
        actionLabel="Sign out"
        onAction={() => logout.mutate()}
      />
    )
  }
  return <Outlet />
}

/** School setup is for the principal and administrators only. */
export function ConfigureOnly() {
  const user = useCurrentUser()
  if (user.role !== 'principal' && user.role !== 'admin') return <Navigate to="/" replace />
  return <Outlet />
}
