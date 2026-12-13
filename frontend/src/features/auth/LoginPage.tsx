import { type FormEvent, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { AlertCircle, CheckCircle2, Loader2 } from 'lucide-react'

import { FullPageSpinner } from '@/components/FullPage'
import { Logo } from '@/components/Logo'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ApiError } from '@/lib/api'
import { safeRedirect } from './safeRedirect'
import { useLogin, useSession } from './session'

export function LoginPage() {
  const session = useSession()
  const login = useLogin()
  const navigate = useNavigate()
  const location = useLocation()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')

  const destination = safeRedirect((location.state as { from?: unknown } | null)?.from)

  if (session.isPending) return <FullPageSpinner />
  if (session.data?.authenticated) return <Navigate to={destination} replace />

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    login.mutate(
      { username: username.trim(), password },
      {
        onSuccess: () => navigate(destination, { replace: true }),
        // Clear the password after a failure so it is not left in the field.
        onError: () => setPassword(''),
      },
    )
  }

  const errorMessage =
    login.error instanceof ApiError
      ? login.error.detail
      : login.error
        ? 'Could not reach the server. Please try again.'
        : null

  return (
    <div className="grid min-h-svh lg:grid-cols-2">
      <aside className="relative hidden overflow-hidden bg-sidebar p-12 text-sidebar-foreground lg:flex lg:flex-col">
        <div
          aria-hidden
          className="pointer-events-none absolute -top-32 -right-32 size-[28rem] rounded-full bg-sidebar-primary/25 blur-3xl"
        />
        <Logo inverted />
        <div className="relative mt-auto max-w-md">
          <h2 className="text-3xl leading-tight font-semibold text-white">
            Every result checked before it reaches a student.
          </h2>
          <p className="mt-4 text-sidebar-foreground/80">
            Marks are checked for gaps and errors before results are computed, so mistakes are
            caught by the system instead of on a mark sheet.
          </p>
          <ul className="mt-8 grid gap-3 text-sm">
            {[
              'Excel upload with row-by-row validation',
              'Automatic discrepancy checks on every paper',
              'Ranks, percentiles and written feedback for students',
            ].map((item) => (
              <li key={item} className="flex items-center gap-2.5">
                <CheckCircle2 className="size-4 text-emerald-300" aria-hidden />
                {item}
              </li>
            ))}
          </ul>
        </div>
        {import.meta.env.VITE_LOGIN_FOOTER && (
          <p className="relative mt-12 text-xs text-sidebar-foreground/50">
            {import.meta.env.VITE_LOGIN_FOOTER}
          </p>
        )}
      </aside>

      <main className="flex items-center justify-center px-4 py-12 sm:px-8">
        <div className="w-full max-w-sm">
          <Logo className="mb-10 lg:hidden" />
          <h1 className="text-2xl font-semibold tracking-tight">Sign in</h1>
          <p className="mt-1.5 text-sm text-muted-foreground">Use the username your college gave you.</p>

          <form onSubmit={handleSubmit} className="mt-8 grid gap-4" noValidate>
            {errorMessage && (
              <Alert variant="destructive">
                <AlertCircle aria-hidden />
                <AlertDescription>{errorMessage}</AlertDescription>
              </Alert>
            )}

            <div className="grid gap-2">
              <Label htmlFor="username">Username</Label>
              <Input
                id="username"
                name="username"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="Username"
                className="h-10"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                autoFocus
              />
            </div>

            <div className="grid gap-2">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                name="password"
                type="password"
                autoComplete="current-password"
                className="h-10"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>

            <Button
              type="submit"
              className="mt-2 h-10 w-full"
              disabled={login.isPending || !username.trim() || !password}
            >
              {login.isPending && <Loader2 className="animate-spin" aria-hidden />}
              Sign in
            </Button>
          </form>

          <p className="mt-8 text-center text-xs text-muted-foreground">
            Forgot your password? Ask your college administrator to reset it.
          </p>
        </div>
      </main>
    </div>
  )
}
