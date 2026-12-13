import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'

import { ErrorAlert, PageHeader } from '@/components/common'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useCurrentUser } from '@/features/auth/currentUser'
import { apiFetch } from '@/lib/api'
import type { SemesterSummary } from '@/types/portal'
import { RaiseQueryDialog } from './RaiseQueryDialog'
import { useMyProfile } from './useMyProfile'
import { useMyQueries } from './useMyQueries'

export function ProfilePage() {
  const profile = useMyProfile()
  const { term_label } = useCurrentUser()
  const semesters = useQuery({
    queryKey: ['my-semesters'],
    queryFn: ({ signal }) => apiFetch<{ results: SemesterSummary[] }>('/me/semesters/', { signal }),
  })
  const options = useMyQueries().data?.options
  const [raising, setRaising] = useState(false)
  const p = profile.data
  const published = semesters.data?.results.filter((s) => s.published) ?? []
  const fields: [string, string | number | null][] = p
    ? [
        ['Name', p.name],
        ['Roll number', p.roll_number],
        ['Enrollment number', p.enrollment_no],
        ['Admission number', p.admission_number],
        ['Branch', p.department],
        [term_label, p.semester],
        ['Section', p.section],
      ]
    : []

  return (
    <div className="grid gap-4">
      <PageHeader title="Profile and marksheet" />
      <ErrorAlert error={profile.error} fallback="Could not load your profile." />
      <Card>
        <CardHeader>
          <CardTitle>Your details</CardTitle>
          <CardDescription>These are printed on your marksheet. You cannot edit them here.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {profile.isPending && <Skeleton className="h-40" />}
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
            {fields.map(([label, value]) => (
              <div key={label} className="flex justify-between gap-3 border-b py-1">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="text-right font-medium">{value || '—'}</dd>
              </div>
            ))}
          </dl>
          <Button variant="outline" className="w-fit" disabled={!options} onClick={() => setRaising(true)}>
            Something wrong? Raise a correction
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Provisional marksheet</CardTitle>
          <CardDescription>
            Each sheet carries a code and QR code that anyone you give it to can check.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ErrorAlert error={semesters.error} fallback="Could not load your results." />
          {semesters.data && published.length === 0 && (
            <p className="text-sm text-muted-foreground">
              A marksheet is available once a result is published.
            </p>
          )}
          <ul className="grid gap-2">
            {published.map((s) => (
              <li key={s.semester} className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm">
                  {term_label} {s.semester}
                  {s.sgpa !== null && ` · SGPA ${s.sgpa}`}
                </span>
                <a
                  href={`/api/me/marksheet/${s.semester}/pdf/`}
                  download
                  className={buttonVariants({ variant: 'outline', size: 'sm' })}
                >
                  <Download aria-hidden /> Download PDF
                </a>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      {raising && options && (
        <RaiseQueryDialog kind="profile_correction" options={options} onClose={() => setRaising(false)} />
      )}
    </div>
  )
}
