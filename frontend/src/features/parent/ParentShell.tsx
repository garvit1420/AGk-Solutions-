import { FileText, IndianRupee, LayoutDashboard, Receipt } from 'lucide-react'

import { PortalShell, type PortalItem } from '@/components/layout/PortalShell'

const ITEMS: PortalItem[] = [
  { to: '/parent', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/parent/report-cards', label: 'Report cards', icon: FileText },
  { to: '/parent/fees', label: 'Fees & payment', icon: IndianRupee },
  { to: '/parent/receipts', label: 'Payment receipts', icon: Receipt },
]

export function ParentShell() {
  return <PortalShell items={ITEMS} />
}
