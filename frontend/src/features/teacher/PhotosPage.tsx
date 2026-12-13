import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate } from 'react-router'

import { ErrorAlert, PageHeader } from '@/components/common'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { useCurrentUser } from '@/features/auth/currentUser'
import { Avatar } from '@/features/student/ProfileHeader'
import { apiFetch } from '@/lib/api'
import type { Profile } from '@/types/portal'

export function PhotosPage() {
  const user = useCurrentUser()
  const queryClient = useQueryClient()
  const [term, setTerm] = useState('')
  const students = useQuery({
    queryKey: ['exam-cell-students', term],
    queryFn: ({ signal }) =>
      apiFetch<{ results: (Profile & { id: number })[] }>('/exam-cell/students/', { signal, query: { q: term } }),
    enabled: user.is_exam_cell && term.trim().length >= 2,
  })
  const upload = useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => {
      const body = new FormData()
      body.set('photo', file)
      return apiFetch(`/exam-cell/students/${id}/photo/`, { method: 'POST', body })
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['exam-cell-students'] }),
  })
  if (!user.is_exam_cell) return <Navigate to="/teacher" replace />

  return (
    <div className="grid gap-4">
      <PageHeader title="Student photos" description="Find a student, then add or replace their photo." />
      <Input
        aria-label="Search students"
        placeholder="Name, enrollment or admission number"
        className="max-w-sm"
        value={term}
        onChange={(e) => setTerm(e.target.value)}
      />
      <ErrorAlert error={students.error ?? upload.error} fallback="That did not work." />
      {students.data?.results.length === 0 && (
        <p className="text-sm text-muted-foreground">No student matches.</p>
      )}
      {students.data?.results.map((s) => (
        <Card key={s.id}>
          <CardContent className="flex flex-wrap items-center gap-3">
            <Avatar profile={s} />
            <div className="min-w-0 flex-1">
              <div className="font-medium">{s.name}</div>
              <div className="text-sm text-muted-foreground">
                {s.admission_number}
                {s.enrollment_no && ` · ${s.enrollment_no}`}
                {s.department && ` · ${s.department}`}
              </div>
            </div>
            <label className={buttonVariants({ variant: 'outline', size: 'sm' })}>
              {s.photo_url ? 'Replace photo' : 'Add photo'}
              <input
                type="file"
                accept="image/jpeg,image/png"
                className="sr-only"
                disabled={upload.isPending}
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) upload.mutate({ id: s.id, file })
                  e.target.value = ''
                }}
              />
            </label>
          </CardContent>
        </Card>
      ))}
    </div>
  )
}
