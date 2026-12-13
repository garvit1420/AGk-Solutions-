import { type FormEvent, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, KeyRound, Loader2 } from 'lucide-react'
import { Navigate, useNavigate } from 'react-router'

import { Logo } from '@/components/Logo'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ApiError, apiFetch } from '@/lib/api'
import type { Session, SessionUser } from '@/types/api'
import { useCurrentUser } from './currentUser'
import { sessionKey } from './session'

/**
 * Also the page a new parent login is forced onto: its first password was
 * printed on a sheet, so nothing else works until they choose their own.
 */
export function ChangePasswordPage() {
  const user = useCurrentUser()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')

  const change = useMutation({
    mutationFn: () =>
      apiFetch<{ changed: true; user: SessionUser }>('/auth/change-password/', {
        method: 'POST',
        body: { current_password: current, new_password: next },
      }),
    onSuccess: (response) => {
      const session: Session = { authenticated: true, user: response.user }
      queryClient.setQueryData(sessionKey, session)
      navigate('/', { replace: true })
    },
    onError: () => {
      setCurrent('')
      setNext('')
      setConfirm('')
    },
  })

  // Parents share the student login, so only the college office may reset it.
  if (user.role === 'student') return <Navigate to="/student" replace />

  const mismatch = confirm !== '' && next !== confirm
  const fieldErrors = change.error instanceof ApiError ? change.error.fieldErrors : {}
  const messages = [...(fieldErrors.current_password ?? []), ...(fieldErrors.new_password ?? [])]
  const fallback =
    change.error instanceof ApiError
      ? messages.length === 0
        ? change.error.detail
        : null
      : change.error
        ? 'Could not reach the server. Please try again.'
        : null

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!mismatch) change.mutate()
  }

  return (
    <div className="flex min-h-svh items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm">
        <Logo className="mb-8" />
        <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
          <KeyRound className="size-5 text-muted-foreground" aria-hidden />
          {user.must_change_password ? 'Choose your own password' : 'Change password'}
        </h1>
        <p className="mt-1.5 text-sm text-muted-foreground">
          {user.must_change_password
            ? 'The college gave you a temporary password. Choose a new one to continue.'
            : 'Use at least 10 characters, and not a common or all-numeric password.'}
        </p>

        <form onSubmit={handleSubmit} className="mt-8 grid gap-4" noValidate>
          {(messages.length > 0 || fallback) && (
            <Alert variant="destructive">
              <AlertCircle aria-hidden />
              <AlertDescription>
                {fallback ?? (
                  <ul className="list-disc pl-4">
                    {messages.map((m) => (
                      <li key={m}>{m}</li>
                    ))}
                  </ul>
                )}
              </AlertDescription>
            </Alert>
          )}

          <div className="grid gap-2">
            <Label htmlFor="current">
              {user.must_change_password ? 'Temporary password' : 'Current password'}
            </Label>
            <Input
              id="current"
              type="password"
              autoComplete="current-password"
              className="h-10"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              required
              autoFocus
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="new">New password</Label>
            <Input
              id="new"
              type="password"
              autoComplete="new-password"
              className="h-10"
              value={next}
              onChange={(e) => setNext(e.target.value)}
              required
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="confirm">Repeat new password</Label>
            <Input
              id="confirm"
              type="password"
              autoComplete="new-password"
              className="h-10"
              aria-invalid={mismatch}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              required
            />
            {mismatch && <p className="text-xs text-destructive">The two passwords do not match.</p>}
          </div>

          <Button
            type="submit"
            className="mt-2 h-10 w-full"
            disabled={change.isPending || !current || next.length < 10 || mismatch || !confirm}
          >
            {change.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Save password
          </Button>
        </form>
      </div>
    </div>
  )
}
