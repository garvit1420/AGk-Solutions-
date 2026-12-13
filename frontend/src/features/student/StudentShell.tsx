import { IndianRupee, LayoutDashboard, Sparkles } from 'lucide-react'

import { PortalShell, type PortalItem } from '@/components/layout/PortalShell'
import { useCurrentUser } from '@/features/auth/currentUser'

const ITEMS: PortalItem[] = [
  { to: '/student', label: 'My results', icon: LayoutDashboard, end: true },
  { to: '/student/analysis', label: 'Study analysis', icon: Sparkles },
]

export function StudentShell() {
  const { features } = useCurrentUser()
  const fees = { to: '/parent/fees', label: 'Fees & payment', icon: IndianRupee }
  return <PortalShell items={features.fees ? [...ITEMS, fees] : ITEMS} wide />
}
