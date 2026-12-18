import { useState, type ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import { KeyRound, LogOut, Menu, X } from 'lucide-react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router'

import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useLogout } from '@/features/auth/session'
import { cn } from '@/lib/utils'

export interface PortalItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
  /** Things waiting for the user on that page. */
  badge?: number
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

/** Page frame for the student, teacher and parent areas: a sidebar of sections. */
export function PortalShell({
  items,
  wide = false,
  banner,
}: {
  items: PortalItem[]
  wide?: boolean
  banner?: ReactNode
}) {
  const user = useCurrentUser()
  const logout = useLogout()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const displayName = user.full_name || user.username

  const sidebar = (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="flex h-16 items-center justify-between px-5">
        <Logo inverted />
        <button
          type="button"
          className="rounded-md p-1 text-sidebar-foreground hover:bg-sidebar-accent lg:hidden"
          onClick={() => setOpen(false)}
          aria-label="Close menu"
        >
          <X className="size-5" />
        </button>
      </div>

      <div className="mx-4 mb-4 rounded-lg bg-sidebar-accent/60 px-3 py-2.5">
        <div className="truncate text-sm font-medium text-sidebar-accent-foreground">{user.school?.name}</div>
        <div className="mt-0.5 text-xs text-sidebar-foreground/70">{user.role_label} portal</div>
      </div>

      <nav className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-3 [scrollbar-color:rgb(255_255_255/0.18)_transparent] [scrollbar-width:thin]" aria-label="Portal sections">
        <ul className="grid grid-cols-1 gap-0.5">
          {items.map(({ to, label, icon: Icon, end, badge }) => (
            <li key={to}>
              <NavLink
                to={to}
                end={end}
                onClick={() => setOpen(false)}
                className={({ isActive }) =>
                  cn(
                    'flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm transition-colors',
                    isActive
                      ? 'bg-sidebar-primary text-sidebar-primary-foreground shadow-sm'
                      : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
                  )
                }
              >
                <Icon className="size-4 shrink-0" aria-hidden />
                <span className="flex-1 truncate">{label}</span>
                {!!badge && (
                  <span className="rounded-full bg-red-600 px-1.5 py-0.5 text-micro font-semibold text-white tabular-nums">
                    {badge}
                  </span>
                )}
              </NavLink>
            </li>
          ))}
          {/* Students share this login with parents, so only the office can reset it. */}
          {user.role !== 'student' && (
          <li>
            <Link
              to="/change-password"
              className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm text-sidebar-foreground transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
            >
              <KeyRound className="size-4 shrink-0" aria-hidden />
              <span className="flex-1 truncate">Change password</span>
            </Link>
          </li>
          )}
        </ul>
      </nav>

      <div className="border-t border-sidebar-border p-3">
        <div className="flex items-center gap-3 rounded-lg px-2 py-2">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-sidebar-primary text-sm font-semibold text-sidebar-primary-foreground">
            {initials(displayName)}
          </div>
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate text-sm font-medium text-sidebar-accent-foreground">{displayName}</div>
            <div className="truncate text-xs text-sidebar-foreground/70">{user.username}</div>
          </div>
          <button
            type="button"
            onClick={() =>
              logout.mutate(undefined, { onSettled: () => navigate('/login', { replace: true }) })
            }
            disabled={logout.isPending}
            className="rounded-md p-2 text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground disabled:opacity-50"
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

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <button
            type="button"
            className="absolute inset-0 bg-foreground/40"
            aria-label="Close menu"
            onClick={() => setOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw] shadow-xl">{sidebar}</aside>
        </div>
      )}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur lg:hidden">
          <div className="flex h-16 items-center gap-3 px-4 sm:px-6">
            <Button variant="ghost" size="icon" onClick={() => setOpen(true)} aria-label="Open menu">
              <Menu />
            </Button>
            <Logo />
          </div>
        </header>
        <main className={cn('mx-auto px-4 py-6 sm:px-6 lg:py-8', wide ? 'max-w-6xl' : 'max-w-4xl')}>
          {banner}
          <Outlet />
        </main>
      </div>
    </div>
  )
}
