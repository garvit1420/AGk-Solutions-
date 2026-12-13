import { Award, FileSpreadsheet, IdCard, MessageSquare } from 'lucide-react'

import { PortalShell, type PortalItem } from '@/components/layout/PortalShell'
import { useCurrentUser } from '@/features/auth/currentUser'

const ITEMS: PortalItem[] = [
  { to: '/teacher', label: 'My papers', icon: FileSpreadsheet, end: true },
  { to: '/teacher/queries', label: 'Queries', icon: MessageSquare },
  { to: '/teacher/results', label: 'Results & feedback', icon: Award },
]

export function TeacherShell() {
  const { is_exam_cell } = useCurrentUser()
  const photos = { to: '/teacher/photos', label: 'Student photos', icon: IdCard }
  return <PortalShell items={is_exam_cell ? [...ITEMS, photos] : ITEMS} wide />
}
