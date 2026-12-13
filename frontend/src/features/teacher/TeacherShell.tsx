import { Award, FileSpreadsheet } from 'lucide-react'

import { PortalShell, type PortalItem } from '@/components/layout/PortalShell'

const ITEMS: PortalItem[] = [
  { to: '/teacher', label: 'My papers', icon: FileSpreadsheet, end: true },
  { to: '/teacher/results', label: 'Results & feedback', icon: Award },
]

export function TeacherShell() {
  return <PortalShell items={ITEMS} wide />
}
