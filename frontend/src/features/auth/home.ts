import type { Role } from '@/types/api'

/** Where each role lands. "/" is the office dashboard. */
export function homeFor(role: Role | ''): string {
  if (role === 'student') return '/student'
  if (role === 'teacher') return '/teacher'
  if (role === 'parent') return '/parent'
  return '/'
}
