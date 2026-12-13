import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorAlert, PageHeader, Select, ToneBadge } from '@/components/common'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useSections, } from '@/features/school/queries'
import { useTerm } from '@/features/term/termContext'
import { apiFetch } from '@/lib/api'
import type { ExamRow } from '@/types/api'

function progress(exam: ExamRow, attendance: boolean) {
  const expected = attendance ? exam.attendance_count : exam.enrolled
  if ((!attendance || exam.attendance_count === 0) && exam.marks_count === 0) {
    return <ToneBadge tone="bad">Not uploaded</ToneBadge>
  }
  if ((attendance && exam.attendance_count < exam.enrolled) || exam.marks_count < expected) {
    return <ToneBadge tone="warn">Incomplete</ToneBadge>
  }
  if (exam.status === 'published') return <ToneBadge tone="info">Published</ToneBadge>
  return <ToneBadge tone="good">Uploaded</ToneBadge>
}

export function ExamsPage() {
  const user = useCurrentUser()
  const { termId, term } = useTerm()
  const sections = useSections()
  const [section, setSection] = useState('')
  const orderedSections = sections.data?.results ?? []

  const exams = useQuery({
    queryKey: ['exams', termId, section],
    queryFn: ({ signal }) =>
      apiFetch<{ results: ExamRow[] }>('/exams/', { signal, query: { term: termId, section } }),
  })

  const rows = exams.data?.results ?? []
  const { attendance } = user.features

  return (
    <div className="grid gap-4">
      <PageHeader
        title="Exams & marks"
        description={`${term.name}: each paper's marks. Open a paper to download its Excel template or upload the filled sheet.`}
      />
      <Card className="py-4">
        <CardContent className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">
            Section
            <Select value={section} onChange={(e) => setSection(e.target.value)}>
              <option value="">All sections</option>
              {orderedSections.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.class_name} - {s.name}
                </option>
              ))}
            </Select>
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
                {attendance && <TableHead className="text-right">Attendance</TableHead>}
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
                    No papers match these filters.{' '}
                    <Link to="/setup" className="font-medium text-foreground underline">
                      Create the exam papers
                    </Link>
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
                  {attendance && (
                    <TableCell className="text-right tabular-nums">
                      {exam.attendance_count}/{exam.enrolled}
                    </TableCell>
                  )}
                  <TableCell className="text-right tabular-nums">
                    {exam.marks_count}/{exam.enrolled}
                  </TableCell>
                  <TableCell>{progress(exam, attendance)}</TableCell>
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
