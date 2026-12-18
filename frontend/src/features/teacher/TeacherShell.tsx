import { Award, FileSpreadsheet, IdCard, MessageSquare, Wrench } from 'lucide-react'

import { PortalShell, type PortalItem } from '@/components/layout/PortalShell'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useMyFixRequests } from '@/features/teacher/useMyFixRequests'

const ITEMS: PortalItem[] = [
  { to: '/teacher', label: 'My subjects', icon: FileSpreadsheet, end: true },
  { to: '/teacher/queries', label: 'Queries', icon: MessageSquare },
  { to: '/teacher/results', label: 'Results & feedback', icon: Award },
]

export function TeacherShell() {
  const { is_exam_cell } = useCurrentUser()
  const photos = { to: '/teacher/photos', label: 'Student photos', icon: IdCard }
  const waiting = useMyFixRequests().data?.open
  const fixes = { to: '/teacher/fixes', label: 'Fix requests', icon: Wrench, badge: waiting }
  const items = [...ITEMS, fixes]
  return <PortalShell items={is_exam_cell ? [...items, photos] : items} wide />
}
