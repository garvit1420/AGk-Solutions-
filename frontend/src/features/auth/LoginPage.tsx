import { type FormEvent, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { AlertCircle, GraduationCap, Loader2 } from 'lucide-react'

import { FullPageSpinner } from '@/components/FullPage'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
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
    <div className="flex min-h-svh items-center justify-center bg-muted/40 px-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <GraduationCap className="size-5" aria-hidden />
          </div>
          <CardTitle className="text-xl">Sign in</CardTitle>
          <CardDescription>Result processing for your school</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="grid gap-4" noValidate>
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
                placeholder="schoolcode.yourname"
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
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>

            <Button
              type="submit"
              className="w-full"
              size="lg"
              disabled={login.isPending || !username.trim() || !password}
            >
              {login.isPending && <Loader2 className="animate-spin" aria-hidden />}
              Sign in
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
