import { IdCard, IndianRupee, LayoutDashboard, MessageSquare, Sparkles } from 'lucide-react'

import { PortalShell, type PortalItem } from '@/components/layout/PortalShell'
import { useCurrentUser } from '@/features/auth/currentUser'
import { ProfileHeader } from './ProfileHeader'

const ITEMS: PortalItem[] = [
  { to: '/student', label: 'My results', icon: LayoutDashboard, end: true },
  { to: '/student/queries', label: 'Queries', icon: MessageSquare },
  { to: '/student/feedback', label: 'Feedback', icon: Sparkles },
  { to: '/student/profile', label: 'Profile and marksheet', icon: IdCard },
]

export function StudentShell() {
  const { features } = useCurrentUser()
  const fees = { to: '/student/fees', label: 'Fees', icon: IndianRupee }
  const [results, ...rest] = ITEMS
  return <PortalShell items={features.fees && results ? [results, fees, ...rest] : ITEMS} wide banner={<ProfileHeader />} />
}
