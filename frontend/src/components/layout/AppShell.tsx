import { useState } from 'react'
import type { LucideIcon } from 'lucide-react'
import {
  Award,
  CalendarRange,
  FileSpreadsheet,
  GraduationCap,
  IndianRupee,
  KeyRound,
  LayoutDashboard,
  LogOut,
  School,
  Menu,
  Settings,
  Sparkles,
  ShieldAlert,
  Users,
  X,
} from 'lucide-react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'

import { Select } from '@/components/common'
import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useLogout } from '@/features/auth/session'
import { useQuery } from '@tanstack/react-query'
import { useTerm } from '@/features/term/termContext'
import { TermProvider } from '@/features/term/TermProvider'
import { apiFetch } from '@/lib/api'
import { cn } from '@/lib/utils'
import type { DashboardData, Role } from '@/types/api'

const STAFF: Role[] = ['principal', 'admin', 'accountant', 'class_teacher', 'subject_teacher']

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  step?: number
  end?: boolean
  roles: Role[]
}

// Mirrors the server's permissions, so nobody is shown a page that would only
// answer "access denied". The server still enforces every rule itself.
const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: 'Overview',
    items: [{ to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true, roles: STAFF }],
  },
  {
    title: 'Result pipeline',
    items: [
      { to: '/fees', label: 'Fees & eligibility', icon: IndianRupee, step: 1, roles: ['principal', 'admin', 'accountant'] },
      {
        to: '/exams',
        label: 'Exams & marks',
        icon: FileSpreadsheet,
        step: 2,
        roles: ['principal', 'admin', 'class_teacher', 'subject_teacher'],
      },
      {
        to: '/validation',
        label: 'Discrepancy check',
        icon: ShieldAlert,
        step: 3,
        roles: ['principal', 'admin', 'class_teacher', 'subject_teacher'],
      },
      { to: '/results', label: 'Results', icon: Award, step: 4, roles: ['principal', 'admin', 'class_teacher'] },
    ],
  },
  {
    title: 'Create',
    items: [{ to: '/documents', label: 'Document studio', icon: Sparkles, roles: ['principal', 'admin', 'class_teacher'] }],
  },
  {
    title: 'Records',
    items: [
      { to: '/students', label: 'Students', icon: Users, roles: STAFF },
      { to: '/setup', label: 'College setup', icon: Settings, roles: ['principal', 'admin'] },
      { to: '/my-class', label: 'Section grade cards', icon: School, roles: ['class_teacher'] },
      { to: '/my-classes', label: 'My sections', icon: GraduationCap, roles: ['class_teacher', 'subject_teacher'] },
      { to: '/my-classes', label: 'Teaching assignments', icon: GraduationCap, roles: ['principal', 'admin'] },
    ],
  },
]

export function AppShell() {
  return (
    <TermProvider>
      <Shell />
    </TermProvider>
  )
}

function initials(name: string) {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase())
      .join('') || '?'
  )
}

function Shell() {
  const user = useCurrentUser()
  const logout = useLogout()
  const navigate = useNavigate()
  const location = useLocation()
  const { termId, terms, setTermId, term } = useTerm()
  const dashboard = useQuery({
    queryKey: ['dashboard', termId],
    queryFn: ({ signal }) => apiFetch<DashboardData>('/dashboard/', { signal, query: { term: termId } }),
    enabled: !!termId,
  })
  const openBlockers = dashboard.data?.validation.open_blockers ?? 0
  const openWarnings = dashboard.data?.validation.open_warnings ?? 0
  // The mobile menu remembers the page it was opened on, so navigating to
  // another page closes it without an extra effect.
  const [drawerPath, setDrawerPath] = useState<string | null>(null)
  const drawerOpen = drawerPath === location.pathname
  const setDrawerOpen = (open: boolean) => setDrawerPath(open ? location.pathname : null)

  // Pipeline steps are numbered by what is shown, so hiding one leaves no gap.
  let step = 0
  const groups = NAV_GROUPS.map((g) => ({
    ...g,
    items: g.items
      .filter((item) => user.role && item.roles.includes(user.role))
      .filter((item) => item.to !== '/fees' || user.features.fees)
      .map((item) => (item.step ? { ...item, step: ++step } : item)),
  })).filter((g) => g.items.length > 0)

  function handleLogout() {
    logout.mutate(undefined, { onSettled: () => navigate('/login', { replace: true }) })
  }

  const displayName = user.full_name || user.username

  const sidebar = (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="flex h-16 items-center justify-between px-5">
        <Logo inverted />
        <button
          type="button"
          className="rounded-md p-1 text-sidebar-foreground hover:bg-sidebar-accent lg:hidden"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close menu"
        >
          <X className="size-5" />
        </button>
      </div>

      <div className="mx-4 mb-4 rounded-lg bg-sidebar-accent/60 px-3 py-2.5">
        <div className="truncate text-sm font-medium text-white">{user.school?.name}</div>
        <div className="mt-0.5 flex items-center gap-1.5 text-xs text-sidebar-foreground/70">
          <CalendarRange className="size-3.5" aria-hidden />
          <span className="truncate" title={term.scheme}>
            Current term: {term.name}
          </span>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto px-3" aria-label="Main">
        {groups.map((group) => (
          <div key={group.title} className="mb-5">
            <div className="px-3 pb-1.5 text-caption font-semibold tracking-wider text-sidebar-foreground/50 uppercase">
              {group.title}
            </div>
            <ul className="grid gap-0.5">
              {group.items.map(({ to, label, icon: Icon, end, step }) => (
                <li key={to}>
                  <NavLink
                    to={to}
                    end={end}
                    className={({ isActive }) =>
                      cn(
                        'group flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors',
                        isActive
                          ? 'bg-sidebar-primary text-sidebar-primary-foreground shadow-sm'
                          : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-white',
                      )
                    }
                  >
                    <Icon className="size-4 shrink-0" aria-hidden />
                    <span className="flex-1 truncate">{label}</span>
                    {to === '/validation' && (openBlockers > 0 || openWarnings > 0) && (
                      <span
                        className={cn(
                          'rounded-full px-1.5 py-0.5 text-micro font-semibold tabular-nums',
                          openBlockers > 0 ? 'bg-red-600 text-white' : 'bg-amber-500 text-white',
                        )}
                        title={
                          openBlockers > 0
                            ? `${openBlockers} open blocker${openBlockers === 1 ? '' : 's'}`
                            : `${openWarnings} open warning${openWarnings === 1 ? '' : 's'}`
                        }
                      >
                        {openBlockers > 0 ? openBlockers : openWarnings}
                      </span>
                    )}
                    {step && (
                      <span className="flex size-5 items-center justify-center rounded-full border border-current/30 text-micro font-semibold opacity-70">
                        {step}
                      </span>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-sidebar-border p-3">
        <div className="flex items-center gap-3 rounded-lg px-2 py-2">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-sidebar-primary text-sm font-semibold text-white">
            {initials(displayName)}
          </div>
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate text-sm font-medium text-white">{displayName}</div>
            <div className="truncate text-xs text-sidebar-foreground/70">
              {user.role_label}
              {user.class_sections.length > 0 &&
                ` · ${user.class_sections.map((s) => s.label.replace(`${user.term_label} `, '')).join(', ')}`}
            </div>
          </div>
          <Link
            to="/change-password"
            className="rounded-md p-2 text-sidebar-foreground hover:bg-sidebar-accent hover:text-white"
            aria-label="Change password"
            title="Change password"
          >
            <KeyRound className="size-4" />
          </Link>
          <button
            type="button"
            onClick={handleLogout}
            disabled={logout.isPending}
            className="rounded-md p-2 text-sidebar-foreground hover:bg-sidebar-accent hover:text-white disabled:opacity-50"
            aria-label="Log out"
            title="Log out"
          >
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </div>
  )

  return (
    <div className="min-h-svh bg-background">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 lg:block">{sidebar}</aside>

      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <button
            type="button"
            className="absolute inset-0 bg-black/40"
            aria-label="Close menu"
            onClick={() => setDrawerOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw] shadow-xl">{sidebar}</aside>
        </div>
      )}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur">
          <div className="mx-auto flex h-16 max-w-7xl items-center gap-3 px-4 sm:px-6">
            <Button
              variant="ghost"
              size="icon"
              className="lg:hidden"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open menu"
            >
              <Menu />
            </Button>
            <div className="min-w-0 lg:hidden">
              <Logo />
            </div>
            <div className="ml-auto flex items-center gap-2">
              <label className="hidden text-sm text-muted-foreground sm:block" htmlFor="term-select">
                Term
              </label>
              <Select
                id="term-select"
                aria-label="Exam term"
                value={termId}
                onChange={(e) => setTermId(Number(e.target.value))}
                className="h-9 max-w-44"
              >
                {terms.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                    {t.exam_count === 0 ? ' (no exams)' : ''}
                  </option>
                ))}
              </Select>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
