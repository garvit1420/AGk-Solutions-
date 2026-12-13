import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ErrorAlert, PageHeader, Select, SuccessAlert, ToneBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { apiFetch } from '@/lib/api'
import type { TeachingOverview, TeachingSection, TeachingSubject } from '@/types/api'

interface Pick {
  section: TeachingSection
  subject: TeachingSubject
}

/** Who teaches which subject in each section. The principal can release any of them. */
export function MyClassesPage() {
  const queryClient = useQueryClient()
  const [sectionId, setSectionId] = useState('')
  const [notice, setNotice] = useState<string | null>(null)

  const teaching = useQuery({
    queryKey: ['teaching'],
    queryFn: ({ signal }) => apiFetch<TeachingOverview>('/teaching/', { signal }),
  })

  const release = useMutation({
    mutationFn: ({ subject }: Pick) => apiFetch(`/teaching/${subject.assignment_id}/`, { method: 'DELETE' }),
    onMutate: () => setNotice(null),
    onSuccess: (_data, { section, subject }) => setNotice(`${subject.name} in ${section.label} is free again.`),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['teaching'] })
      // The paper lists show who teaches what.
      void queryClient.invalidateQueries({ queryKey: ['exams'] })
    },
  })

  const data = teaching.data
  const sections = data?.sections ?? []
  const chosen = sections.find((s) => String(s.id) === sectionId)

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Teaching assignments"
        description={`Who teaches which subject in each section${data ? ` in ${data.academic_year}` : ''}. Release a subject to take it off a teacher.`}
      />

      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={teaching.error} fallback="Could not load the sections." />
      <ErrorAlert error={release.error} fallback="Could not release this subject." />

      <Card className="py-4">
        <CardContent className="grid gap-4">
          <label className="grid max-w-xs gap-1 text-sm">
            Section
            <Select value={sectionId} onChange={(e) => setSectionId(e.target.value)}>
              <option value="">Select a section…</option>
              {sections.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </Select>
          </label>

          {chosen && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Subject</TableHead>
                  <TableHead>Teacher</TableHead>
                  <TableHead className="text-right" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {chosen.subjects.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={3} className="py-8 text-center text-muted-foreground">
                      No subjects are set up for this section yet.
                    </TableCell>
                  </TableRow>
                )}
                {chosen.subjects.map((subject) => (
                  <TableRow key={subject.id}>
                    <TableCell className="font-medium">{subject.name}</TableCell>
                    <TableCell>
                      {subject.teacher ? (
                        <ToneBadge tone="good">{subject.teacher}</ToneBadge>
                      ) : (
                        <span className="text-muted-foreground">Nobody yet</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right">
                      {subject.can_release && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={release.isPending}
                          onClick={() => release.mutate({ section: chosen, subject })}
                        >
                          Release
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          {data && !chosen && (
            <p className="text-sm text-muted-foreground">Select a section to see its subjects.</p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
