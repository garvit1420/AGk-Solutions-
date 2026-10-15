import type { LucideIcon } from 'lucide-react'
import {
  Award,
  FileSpreadsheet,
  GraduationCap,
  IndianRupee,
  LayoutDashboard,
  LogOut,
  ShieldAlert,
  Users,
} from 'lucide-react'
import { NavLink, Outlet, useNavigate } from 'react-router'

import { Select } from '@/components/common'
import { Button } from '@/components/ui/button'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useLogout } from '@/features/auth/session'
import { useTerm } from '@/features/term/termContext'
import { TermProvider } from '@/features/term/TermProvider'
import { cn } from '@/lib/utils'
import type { Role } from '@/types/api'

const STAFF: Role[] = ['principal', 'admin', 'accountant', 'class_teacher', 'subject_teacher']

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
  roles: Role[]
}

// Mirrors the server's permissions, so nobody is shown a page that would only
// answer "access denied". The server still enforces every rule itself.
const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true, roles: STAFF },
  { to: '/fees', label: 'Fees', icon: IndianRupee, roles: ['principal', 'admin', 'accountant'] },
  { to: '/exams', label: 'Exams', icon: FileSpreadsheet, roles: ['principal', 'admin', 'class_teacher', 'subject_teacher'] },
  { to: '/validation', label: 'Discrepancies', icon: ShieldAlert, roles: ['principal', 'admin', 'class_teacher', 'subject_teacher'] },
  { to: '/results', label: 'Results', icon: Award, roles: ['principal', 'admin', 'class_teacher'] },
  { to: '/students', label: 'Students', icon: Users, roles: STAFF },
]

export function AppShell() {
  return (
    <TermProvider>
      <Shell />
    </TermProvider>
  )
}

function Shell() {
  const user = useCurrentUser()
  const logout = useLogout()
  const navigate = useNavigate()
  const { termId, terms, setTermId } = useTerm()
  const items = NAV_ITEMS.filter((item) => user.role && item.roles.includes(user.role))

  function handleLogout() {
    logout.mutate(undefined, { onSettled: () => navigate('/login', { replace: true }) })
  }

  return (
    <div className="min-h-svh bg-muted/40">
      <header className="sticky top-0 z-10 border-b bg-background">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-3 px-4">
          <div className="flex min-w-0 items-center gap-2 font-semibold">
            <GraduationCap className="size-5 shrink-0" aria-hidden />
            <span className="hidden truncate sm:inline">{user.school?.name}</span>
          </div>

          <nav className="ml-2 hidden items-center gap-0.5 lg:flex" aria-label="Main">
            {items.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm transition-colors',
                    isActive ? 'bg-muted font-medium text-foreground' : 'text-muted-foreground hover:text-foreground',
                  )
                }
              >
                <Icon className="size-4" aria-hidden />
                {label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-3">
            <Select
              aria-label="Exam term"
              value={termId}
              onChange={(e) => setTermId(Number(e.target.value))}
              className="max-w-40"
            >
              {terms.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                  {t.exam_count === 0 ? ' (no exams)' : ''}
                </option>
              ))}
            </Select>
            <div className="hidden text-right text-sm leading-tight md:block">
              <div className="font-medium">{user.full_name || user.username}</div>
              <div className="text-xs text-muted-foreground">{user.role_label}</div>
            </div>
            <Button variant="outline" size="sm" onClick={handleLogout} disabled={logout.isPending}>
              <LogOut aria-hidden />
              <span className="hidden sm:inline">Log out</span>
            </Button>
          </div>
        </div>

        <nav className="flex gap-1 overflow-x-auto border-t px-4 py-1 lg:hidden" aria-label="Main">
          {items.map(({ to, label, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  'shrink-0 rounded-md px-3 py-1.5 text-sm',
                  isActive ? 'bg-muted font-medium' : 'text-muted-foreground',
                )
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}
