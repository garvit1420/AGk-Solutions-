import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ErrorAlert, PageHeader, Select, SuccessAlert } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import type { TeachingOverview, TeachingSection, TeachingSubject } from '@/types/api'

interface Change {
  section: TeachingSection
  subject: TeachingSubject
  teacherId: string
}

const draftKey = (section: TeachingSection, subject: TeachingSubject) => `${section.id}:${subject.id}`

/** Who teaches which subject in each section. The principal chooses the teacher. */
export function MyClassesPage() {
  const queryClient = useQueryClient()
  const [sectionId, setSectionId] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  // Teachers picked but not saved yet, by section and subject.
  const [drafts, setDrafts] = useState<Record<string, string>>({})

  const { termId } = useTerm()

  const teaching = useQuery({
    queryKey: ['teaching', termId],
    queryFn: ({ signal }) => apiFetch<TeachingOverview>('/teaching/', { signal, query: { term: termId } }),
  })

  const save = useMutation({
    mutationFn: async (changes: Change[]) => {
      for (const { section, subject, teacherId } of changes) {
        // An empty teacher id takes the subject off whoever has it.
        if (teacherId) {
          await apiFetch('/teaching/', {
            method: 'POST',
            body: { section: section.id, subject: subject.id, teacher: Number(teacherId), term: termId },
          })
        } else {
          await apiFetch(`/teaching/${subject.assignment_id}/`, { method: 'DELETE' })
        }
      }
    },
    onMutate: () => setNotice(null),
    onSuccess: (_data, changes) => {
      setDrafts({})
      setNotice(changes.length === 1 ? 'Saved 1 change.' : `Saved ${changes.length} changes.`)
    },
    // Waiting for the reload keeps the lists from flashing the old teachers.
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ['teaching'] }),
        // The paper lists show who teaches what.
        queryClient.invalidateQueries({ queryKey: ['exams'] }),
      ]),
  })

  const data = teaching.data
  const sections = data?.sections ?? []
  const chosen = sections.find((s) => String(s.id) === sectionId)
  // Only picks that differ from what is stored count as unsaved.
  const changes: Change[] = sections.flatMap((section) =>
    section.subjects.flatMap((subject) => {
      const teacherId = drafts[draftKey(section, subject)]
      return teacherId === undefined || teacherId === String(subject.teacher_id ?? '')
        ? []
        : [{ section, subject, teacherId }]
    }),
  )

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Teaching assignments"
        description={`Who teaches which subject in each section${data ? ` in ${data.academic_year}` : ''}. Choose the teacher for each subject.`}
      />

      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={teaching.error} fallback="Could not load the sections." />
      <ErrorAlert error={save.error} fallback="Could not save the teachers." />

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
                </TableRow>
              </TableHeader>
              <TableBody>
                {chosen.subjects.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={2} className="py-8 text-center text-muted-foreground">
                      No subjects are set up for this section yet.
                    </TableCell>
                  </TableRow>
                )}
                {chosen.subjects.map((subject) => (
                  <TableRow key={subject.id}>
                    <TableCell className="font-medium">{subject.name}</TableCell>
                    <TableCell>
                      <Select
                        aria-label={`Teacher of ${subject.name}`}
                        value={drafts[draftKey(chosen, subject)] ?? subject.teacher_id ?? ''}
                        disabled={save.isPending}
                        onChange={(e) => {
                          setNotice(null)
                          setDrafts({ ...drafts, [draftKey(chosen, subject)]: e.target.value })
                        }}
                        className="max-w-64"
                      >
                        <option value="">Nobody yet</option>
                        {(data?.teachers ?? [])
                          .filter((t) => !subject.department_id || t.department_id === subject.department_id)
                          .map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.name}
                            </option>
                          ))}
                      </Select>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          {data && !chosen && (
            <p className="text-sm text-muted-foreground">Select a section to see its subjects.</p>
          )}

          {data && (chosen || changes.length > 0) && (
            <div className="flex flex-wrap items-center justify-end gap-3">
              {changes.length > 0 && (
                <span className="mr-auto text-sm text-muted-foreground">
                  {changes.length === 1 ? '1 unsaved change' : `${changes.length} unsaved changes`}
                </span>
              )}
              <Button
                variant="outline"
                disabled={changes.length === 0 || save.isPending}
                onClick={() => setDrafts({})}
              >
                Cancel
              </Button>
              <Button disabled={changes.length === 0 || save.isPending} onClick={() => save.mutate(changes)}>
                {save.isPending ? 'Saving…' : 'Save'}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
