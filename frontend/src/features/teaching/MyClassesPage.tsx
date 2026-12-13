import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Undo2 } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorAlert, PageHeader, Select, SuccessAlert, ToneBadge } from '@/components/common'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { apiFetch } from '@/lib/api'
import type { TeachingOverview, TeachingSection, TeachingSubject } from '@/types/api'

interface Pick {
  section: TeachingSection
  subject: TeachingSubject
}

/**
 * Teachers pick the classes they teach. Each class-and-subject can have one
 * teacher, so picking one somebody else already has shows who holds it.
 * The principal and admins see the same table and can release any class.
 */
export function MyClassesPage() {
  const queryClient = useQueryClient()
  const user = useCurrentUser()
  // A class teacher lands on their own class straight away.
  const [sectionId, setSectionId] = useState(() => String(user.class_sections[0]?.id ?? ''))
  const [notice, setNotice] = useState<string | null>(null)

  const teaching = useQuery({
    queryKey: ['teaching'],
    queryFn: ({ signal }) => apiFetch<TeachingOverview>('/teaching/', { signal }),
  })

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ['teaching'] })
    // The paper lists ("only my subjects") depend on who teaches what.
    void queryClient.invalidateQueries({ queryKey: ['exams'] })
  }

  const claim = useMutation({
    mutationFn: ({ section, subject }: Pick) =>
      apiFetch<{ detail: string }>('/teaching/', {
        method: 'POST',
        body: { section: section.id, subject: subject.id },
      }),
    onMutate: () => setNotice(null),
    onSuccess: (r) => setNotice(r.detail),
    // A refusal usually means someone else got there first, so show the table as it is now.
    onSettled: refresh,
  })

  const release = useMutation({
    mutationFn: ({ subject }: Pick) => apiFetch(`/teaching/${subject.assignment_id}/`, { method: 'DELETE' }),
    onMutate: () => setNotice(null),
    onSuccess: (_data, { section, subject }) => setNotice(`${subject.name} in ${section.label} is free again.`),
    onSettled: refresh,
  })

  const data = teaching.data
  const allSections = data?.sections ?? []
  // A class teacher is shown their own class only.
  const ownIds = new Set(user.class_sections.map((c) => c.id))
  const sections = ownIds.size > 0 ? allSections.filter((s) => ownIds.has(s.id)) : allSections
  const chosen = sections.find((s) => String(s.id) === sectionId)
  const mine: Pick[] = allSections.flatMap((section) =>
    section.subjects.filter((subject) => subject.mine).map((subject) => ({ section, subject })),
  )
  const canChoose = data?.can_choose ?? false
  const busy = claim.isPending || release.isPending

  return (
    <div className="grid gap-4">
      <PageHeader
        title={canChoose ? 'My sections' : 'Teaching assignments'}
        description={
          canChoose
            ? `Choose the sections and subjects you teach${data ? ` in ${data.academic_year}` : ''}. Each one can have only one teacher, and you can enter marks only for the ones you choose.`
            : 'Who teaches which subject in each section. You can release a subject so the right teacher can choose it.'
        }
      />

      {user.class_sections.length > 0 && (
        <Alert>
          <AlertDescription className="flex flex-wrap items-center gap-3 text-foreground">
            <span>
              You are the class coordinator of{' '}
              <strong>{user.class_sections.map((s) => s.label).join(', ')}</strong>. Its marks and grade cards are on
              a separate page.
            </span>
            <Link to="/my-class" className={buttonVariants({ size: 'sm' })}>
              Open my section
            </Link>
          </AlertDescription>
        </Alert>
      )}

      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      <ErrorAlert error={teaching.error} fallback="Could not load the sections." />
      <ErrorAlert error={claim.error} fallback="Could not choose this subject." />
      <ErrorAlert error={release.error} fallback="Could not release this subject." />

      {canChoose && (
        <Card className="py-4">
          <CardHeader className="pb-0">
            <CardTitle className="text-base">Sections I teach ({mine.length})</CardTitle>
          </CardHeader>
          <CardContent>
            {teaching.isPending && <Skeleton className="h-8" />}
            {data && mine.length === 0 && (
              <p className="text-sm text-muted-foreground">
                You have not chosen any section yet. Pick a section below, then mark the subjects you teach in it.
              </p>
            )}
            <ul className="flex flex-wrap gap-2">
              {mine.map(({ section, subject }) => (
                <li
                  key={`${section.id}:${subject.id}`}
                  className="flex items-center gap-2 rounded-lg border bg-muted/40 py-1.5 pr-1.5 pl-3 text-sm"
                >
                  <span>
                    <span className="font-medium">{subject.name}</span> · {section.label}
                  </span>
                  {subject.has_marks && <ToneBadge tone="info">Marks entered</ToneBadge>}
                  {subject.can_release && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => release.mutate({ section, subject })}
                      aria-label={`Undo ${subject.name} in ${section.label}`}
                    >
                      <Undo2 aria-hidden /> Undo
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      <Card className="py-4">
        <CardContent className="grid gap-4">
          <label className="grid max-w-xs gap-1 text-sm">
            {canChoose ? 'Choose a section' : 'Section'}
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
                {chosen.subjects.map((subject) => {
                  const pick = { section: chosen, subject }
                  return (
                    <TableRow key={subject.id}>
                      <TableCell className="font-medium">{subject.name}</TableCell>
                      <TableCell>
                        {subject.mine ? (
                          <ToneBadge tone="good">You</ToneBadge>
                        ) : subject.teacher ? (
                          <ToneBadge tone="warn">Taken by {subject.teacher}</ToneBadge>
                        ) : (
                          <span className="text-muted-foreground">Nobody yet</span>
                        )}
                      </TableCell>
                      <TableCell className="text-right">
                        {canChoose && !subject.teacher && (
                          <Button size="sm" disabled={busy} onClick={() => claim.mutate(pick)}>
                            {claim.isPending && claim.variables?.subject.id === subject.id && (
                              <Loader2 className="animate-spin" aria-hidden />
                            )}
                            I teach this
                          </Button>
                        )}
                        {subject.can_release && !subject.mine && (
                          <Button size="sm" variant="outline" disabled={busy} onClick={() => release.mutate(pick)}>
                            Release
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  )
                })}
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
