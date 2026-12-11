import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorAlert, PageHeader, Select, ToneBadge } from '@/components/common'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useSections } from '@/features/school/queries'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import type { ExamRow } from '@/types/api'

function progress(exam: ExamRow) {
  if (exam.attendance_count === 0 && exam.marks_count === 0) {
    return <ToneBadge tone="bad">Not uploaded</ToneBadge>
  }
  if (exam.attendance_count < exam.enrolled || exam.marks_count < exam.attendance_count) {
    return <ToneBadge tone="warn">Incomplete</ToneBadge>
  }
  if (exam.status === 'published') return <ToneBadge tone="info">Published</ToneBadge>
  return <ToneBadge tone="good">Uploaded</ToneBadge>
}

export function ExamsPage() {
  const user = useCurrentUser()
  const { termId, term } = useTerm()
  const sections = useSections()
  const isSubjectTeacher = user.role === 'subject_teacher'
  const [section, setSection] = useState('')
  const [mine, setMine] = useState(isSubjectTeacher)
  const [show, setShow] = useState<'all' | 'pending'>('all')

  const exams = useQuery({
    queryKey: ['exams', termId, section, mine],
    queryFn: ({ signal }) =>
      apiFetch<{ results: ExamRow[] }>('/exams/', {
        signal,
        query: { term: termId, section, mine: mine ? '1' : '' },
      }),
  })

  const rows = (exams.data?.results ?? []).filter(
    (e) => show === 'all' || e.attendance_count < e.enrolled || e.marks_count < e.attendance_count,
  )

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Exams & marks"
        description={`${term.name}: each paper's attendance and marks. Open a paper to download its Excel template or upload the filled sheet.`}
      />
      <Card className="py-4">
        <CardContent className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">
            Section
            <Select value={section} onChange={(e) => setSection(e.target.value)}>
              <option value="">All sections</option>
              {sections.data?.results.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.class_name} - {s.name}
                </option>
              ))}
            </Select>
          </label>
          <label className="grid gap-1 text-sm">
            Show
            <Select value={show} onChange={(e) => setShow(e.target.value as 'all' | 'pending')}>
              <option value="all">All papers</option>
              <option value="pending">Pending upload only</option>
            </Select>
          </label>
          <label className="flex items-center gap-2 pb-1.5 text-sm">
            <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />
            Only my subjects
          </label>
          <span className="ml-auto text-sm text-muted-foreground">{rows.length} papers</span>
        </CardContent>
      </Card>

      <ErrorAlert error={exams.error} fallback="Could not load exams." />
      <Card className="py-0">
        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Paper</TableHead>
                <TableHead>Section</TableHead>
                <TableHead className="hidden md:table-cell">Teacher</TableHead>
                <TableHead className="text-right">Attendance</TableHead>
                <TableHead className="text-right">Marks</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="pr-4" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {exams.isPending &&
                Array.from({ length: 8 }, (_, i) => (
                  <TableRow key={i}>
                    <TableCell colSpan={7} className="px-4">
                      <Skeleton className="h-5" />
                    </TableCell>
                  </TableRow>
                ))}
              {exams.data && rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                    {mine ? (
                      <>
                        No papers are assigned to you for this term.{' '}
                        {user.role !== 'principal' && user.role !== 'admin' && (
                          <Link to="/my-classes" className="font-medium text-foreground underline">
                            Choose the classes you teach
                          </Link>
                        )}
                      </>
                    ) : (
                      <>
                        No papers match these filters.{' '}
                        {(user.role === 'principal' || user.role === 'admin') && (
                          <Link to="/setup" className="font-medium text-foreground underline">
                            Create the exam papers
                          </Link>
                        )}
                      </>
                    )}
                  </TableCell>
                </TableRow>
              )}
              {rows.map((exam) => (
                <TableRow key={exam.id}>
                  <TableCell className="pl-4">
                    <Link to={`/exams/${exam.id}`} className="font-medium hover:underline">
                      {exam.subject}
                    </Link>
                    <div className="text-xs text-muted-foreground">
                      {exam.component} · max {Number(exam.max_marks)}
                    </div>
                  </TableCell>
                  <TableCell>{exam.section}</TableCell>
                  <TableCell className="hidden md:table-cell">{exam.teacher ?? '—'}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {exam.attendance_count}/{exam.enrolled}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {exam.marks_count}/{exam.enrolled}
                  </TableCell>
                  <TableCell>{progress(exam)}</TableCell>
                  <TableCell className="pr-4 text-right">
                    <Link
                      to={`/exams/${exam.id}`}
                      aria-label={`Open ${exam.subject} ${exam.section}`}
                      className="inline-flex text-muted-foreground hover:text-foreground"
                    >
                      <ChevronRight className="size-4" />
                    </Link>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
