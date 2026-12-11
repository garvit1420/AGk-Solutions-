import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, KeyRound, Loader2, TriangleAlert } from 'lucide-react'

import { ErrorAlert } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { apiFetch } from '@/lib/api'
import type { ParentLogin, ParentLoginResult, ParentLoginSummary } from '@/types/api'

// A cell that starts with these is read as a formula by Excel. A guardian's
// name comes from an uploaded sheet, so it is neutralised before it is saved.
function csvCell(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value
  return `"${safe.replace(/"/g, '""')}"`
}

function downloadCsv(logins: ParentLogin[], fileName: string, header: string[]) {
  const rows = logins.map((l) =>
    [l.username, l.password ?? '(existing login, password unchanged)', l.guardian, l.phone, l.children.join(', ')]
      .map(csvCell)
      .join(','),
  )
  const blob = new Blob([`﻿${[header.map(csvCell).join(','), ...rows].join('\r\n')}`], {
    type: 'text/csv;charset=utf-8',
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  URL.revokeObjectURL(url)
}

interface PanelConfig {
  title: string
  summaryUrl: string
  createUrl: string
  queryKey: string
  button: string
  unit: string
  fileName: string
  csvHeader: string[]
  columns: [string, string]
  help: string
}

const PARENT_CONFIG: PanelConfig = {
  title: 'Parent portal logins',
  summaryUrl: '/parents/summary/',
  createUrl: '/parents/create-logins/',
  queryKey: 'parent-login-summary',
  button: 'Create parent logins',
  unit: 'families',
  fileName: 'parent-logins.csv',
  csvHeader: ['Username', 'Temporary password', 'Guardian', 'Phone', 'Children'],
  columns: ['Guardian', 'Children'],
  help: 'Parents sign in with the username below and a temporary password, then pay fees online. Siblings with the same guardian phone share one login.',
}

const STUDENT_CONFIG: PanelConfig = {
  title: 'Student portal logins',
  summaryUrl: '/students-login/summary/',
  createUrl: '/students-login/create/',
  queryKey: 'student-login-summary',
  button: 'Create student logins',
  unit: 'students',
  fileName: 'student-logins.csv',
  csvHeader: ['Username', 'Temporary password', 'Student', 'Roll no.', 'Name'],
  columns: ['Student', 'Roll no.'],
  help: 'Each student signs in with their own name as the username and their roll number as the password. They must choose a new password at first sign-in, then see their fees and report cards and can pay online.',
}

export function ParentLoginsPanel() {
  return <LoginsPanel config={PARENT_CONFIG} />
}

export function StudentLoginsPanel() {
  return <LoginsPanel config={STUDENT_CONFIG} />
}

/** Principal/admin tool: give each family or student a portal login. */
function LoginsPanel({ config }: { config: PanelConfig }) {
  const queryClient = useQueryClient()
  const [result, setResult] = useState<ParentLoginResult | null>(null)

  const summary = useQuery({
    queryKey: [config.queryKey],
    queryFn: ({ signal }) => apiFetch<ParentLoginSummary>(config.summaryUrl, { signal }),
  })
  const create = useMutation({
    mutationFn: () => apiFetch<ParentLoginResult>(config.createUrl, { method: 'POST' }),
    onSuccess: (r) => {
      setResult(r)
      queryClient.setQueryData([config.queryKey], r)
    },
  })

  const s = result ?? summary.data
  const newLogins = result?.logins.filter((l) => l.is_new) ?? []

  return (
    <Card className="py-4">
      <CardContent className="grid gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-medium">
              <KeyRound className="size-4 text-muted-foreground" aria-hidden />
              {config.title}
            </h2>
            <p className="text-xs text-muted-foreground">
              {s
                ? `${s.linked.toLocaleString('en-IN')} of ${s.students.toLocaleString('en-IN')} students have a login. ` +
                  (s.waiting_for_login
                    ? `${s.waiting_for_login.toLocaleString('en-IN')} are waiting for one. `
                    : 'Nobody is waiting. ') +
                  (s.no_phone ? `${s.no_phone.toLocaleString('en-IN')} have no guardian phone number, so cannot get one.` : '')
                : 'Loading…'}
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">{config.help}</p>
          </div>
          <Button
            variant="outline"
            disabled={create.isPending || !s || s.waiting_for_login === 0}
            onClick={() => create.mutate()}
          >
            {create.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <KeyRound aria-hidden />}
            {config.button}
            {s && s.waiting_for_login > 0 ? ` (${Math.min(s.waiting_for_login, s.per_run)} ${config.unit})` : ''}
          </Button>
        </div>

        <ErrorAlert error={create.error} fallback="Could not create the logins." />

        {result && result.created === 0 && (
          <p className="text-sm text-muted-foreground">No new logins were needed.</p>
        )}

        {newLogins.length > 0 && (
          <>
            <Alert variant="destructive">
              <TriangleAlert aria-hidden />
              <AlertDescription>
                <strong>Save these passwords now.</strong> They are shown only this once and cannot be
                looked up later. Download the sheet and hand each person their own row.
                {result && result.waiting_for_login > 0 &&
                  ` ${result.waiting_for_login} families are still waiting: click the button again for the next batch.`}
              </AlertDescription>
            </Alert>
            <div>
              <Button onClick={() => downloadCsv(result?.logins ?? [], config.fileName, config.csvHeader)}>
                <Download aria-hidden /> Download logins (CSV)
              </Button>
            </div>
            <div className="max-h-72 overflow-auto rounded-lg border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Username</TableHead>
                    <TableHead>Temporary password</TableHead>
                    <TableHead className="hidden md:table-cell">{config.columns[0]}</TableHead>
                    <TableHead>{config.columns[1]}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {newLogins.map((l) => (
                    <TableRow key={l.username}>
                      <TableCell className="font-mono text-xs">{l.username}</TableCell>
                      <TableCell className="font-mono text-xs">{l.password}</TableCell>
                      <TableCell className="hidden md:table-cell">{l.guardian || '—'}</TableCell>
                      <TableCell>{config === STUDENT_CONFIG ? l.phone : l.children.join(', ')}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
