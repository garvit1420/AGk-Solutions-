import { KeyRound, LogOut } from 'lucide-react'
import { Link, Outlet, useNavigate } from 'react-router'

import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useLogout } from '@/features/auth/session'

/**
 * Page frame for school setup. It has no sidebar and no exam-term picker on
 * purpose: a brand-new school has no exam terms yet, and the staff shell
 * cannot open without them, so setup must work without it.
 */
export function SetupShell() {
  const user = useCurrentUser()
  const logout = useLogout()
  const navigate = useNavigate()

  return (
    <div className="min-h-svh bg-background">
      <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-4xl items-center gap-3 px-4 sm:px-6">
          <Link to="/" aria-label="Home">
            <Logo />
          </Link>
          <div className="ml-auto flex items-center gap-1">
            <span className="mr-2 hidden text-sm text-muted-foreground sm:block">{user.school?.name}</span>
            <Link to="/change-password" className={buttonVariants({ variant: 'ghost', size: 'sm' })}>
              <KeyRound aria-hidden /> <span className="hidden sm:inline">Change password</span>
            </Link>
            <Button
              variant="ghost"
              size="sm"
              disabled={logout.isPending}
              onClick={() => logout.mutate(undefined, { onSettled: () => navigate('/login', { replace: true }) })}
            >
              <LogOut aria-hidden /> <span className="hidden sm:inline">Log out</span>
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-4xl px-4 py-6 sm:px-6 lg:py-8">
        <Outlet />
      </main>
    </div>
  )
}
