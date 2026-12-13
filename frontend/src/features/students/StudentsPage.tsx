import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { ChevronLeft, ChevronRight, Download, Search, Upload } from 'lucide-react'

import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { SuccessAlert } from '@/components/common'
import { UploadBox } from '@/components/UploadBox'
import { ParentLoginsPanel, StudentLoginsPanel } from './ParentLoginsPanel'
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button-variants'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useCurrentUser } from '@/features/auth/currentUser'
import { useStudentClasses, useStudents } from '@/features/school/queries'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'
import { ApiError, apiFetch } from '@/lib/api'
import type { UploadResponse } from '@/types/api'

const PAGE_SIZE = 50
// Same roles the server allows to add students (principal and school admin).
const ONBOARDING_ROLES = new Set(['principal', 'admin'])

export function StudentsPage() {
  const user = useCurrentUser()
  const term = user.term_label
  const queryClient = useQueryClient()
  const canAdd = ONBOARDING_ROLES.has(user.role)
  // Teachers see only their own classes' students, and not the guardians' phone numbers.
  const isTeacher = user.role === 'class_teacher' || user.role === 'subject_teacher'
  const columns = isTeacher ? 5 : 6
  const [notice, setNotice] = useState<string | null>(null)
  const [searchInput, setSearchInput] = useState('')
  const [page, setPage] = useState(1)
  const search = useDebouncedValue(searchInput.trim())

  // One class at a time. A class teacher opens on their own class; everyone else on the first.
  const classes = useStudentClasses()
  const [params, setParams] = useSearchParams()
  const picked = params.get('section')
  const fallback = classes.data?.find((c) => c.mine) ?? classes.data?.[0]
  const section = picked === 'all' && !isTeacher ? '' : picked && picked !== 'all' ? picked : String(fallback?.id ?? '')
  const classLabel = new Map((classes.data ?? []).map((c) => [c.id, c.label]))
  const chosenClass = classes.data?.find((c) => String(c.id) === section)
  const students = useStudents({ search, page, section, enabled: classes.isSuccess })

  function pickClass(value: string) {
    setParams({ section: value }, { replace: true })
    setPage(1)
  }
  const total = students.data?.count ?? 0
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))

  function handleSearchChange(value: string) {
    setSearchInput(value)
    setPage(1)
  }

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Students</h1>
          <p className="text-sm text-muted-foreground">
            {students.data ? `${total.toLocaleString('en-IN')} ${chosenClass ? `in ${chosenClass.label}` : 'on record'}` : 'Loading…'}
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search
            className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            type="search"
            placeholder="Search name or admission no."
            aria-label="Search students"
            className="pl-8"
            value={searchInput}
            onChange={(e) => handleSearchChange(e.target.value)}
          />
        </div>
      </div>

      {classes.data && classes.data.length > 0 && (
        <div className="flex flex-wrap gap-2" role="tablist" aria-label={term}>
          {!isTeacher && (
            <Button
              role="tab"
              aria-selected={section === ''}
              size="sm"
              variant={section === '' ? 'default' : 'outline'}
              onClick={() => pickClass('all')}
            >
              All {term}s
            </Button>
          )}
          {classes.data.map((c) => (
            <Button
              key={c.id}
              role="tab"
              aria-selected={String(c.id) === section}
              size="sm"
              variant={String(c.id) === section ? 'default' : 'outline'}
              onClick={() => pickClass(String(c.id))}
            >
              {c.label}
              {c.mine && ' (my section)'}
              <span className="ml-1 opacity-70">· {c.students}</span>
            </Button>
          ))}
        </div>
      )}

      {canAdd && (
        <Card className="py-4">
          <CardContent className="grid gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-medium">Add students from Excel</h2>
                <p className="text-xs text-muted-foreground">
                  Download the template, fill one row per student (admission no., name, {term.toLowerCase()},
                  section), then upload it. A sheet with any invalid row is rejected whole, so
                  nothing is half-imported. New {term}s and sections are created automatically.
                </p>
              </div>
              <a
                href="/api/students/template/"
                className={buttonVariants({ variant: 'outline' })}
                download
              >
                <Download aria-hidden /> Download template
              </a>
            </div>
            <UploadBox
              label="Upload student list"
              hint="Excel (.xlsx) or CSV, up to 2,000 rows"
              icon={Upload}
              upload={(file) => {
                const form = new FormData()
                form.append('file', file)
                return apiFetch<UploadResponse>('/students/upload/', { method: 'POST', body: form })
              }}
              onSuccess={(r) => {
                const extras = [
                  r.classes_created ? `${r.classes_created} new ${term.toLowerCase()}(s)` : '',
                  r.sections_created ? `${r.sections_created} new section(s)` : '',
                ].filter(Boolean)
                setNotice(
                  `Added ${r.rows_imported} students${extras.length ? ` and ${extras.join(', ')}` : ''}.`,
                )
                setPage(1)
                for (const key of ['students', 'sections', 'class-levels', 'dashboard']) {
                  void queryClient.invalidateQueries({ queryKey: [key] })
                }
              }}
            />
          </CardContent>
        </Card>
      )}
      {notice && <SuccessAlert>{notice}</SuccessAlert>}
      {canAdd && <ParentLoginsPanel />}
      {canAdd && <StudentLoginsPanel />}

      {students.isError && (
        <Alert variant="destructive">
          <AlertDescription>
            {students.error instanceof ApiError
              ? students.error.detail
              : 'Could not load students.'}
          </AlertDescription>
        </Alert>
      )}

      <Card className="py-0">
        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-16 pl-4">Roll</TableHead>
                <TableHead>Admission No.</TableHead>
                <TableHead>Name</TableHead>
                <TableHead className="hidden md:table-cell">Guardian</TableHead>
                {!isTeacher && <TableHead className="hidden md:table-cell">Phone</TableHead>}
                <TableHead className="pr-4 text-right">Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {students.isPending &&
                Array.from({ length: 8 }, (_, i) => (
                  <TableRow key={i}>
                    <TableCell colSpan={columns} className="px-4">
                      <Skeleton className="h-5 w-full" />
                    </TableCell>
                  </TableRow>
                ))}

              {students.data?.results.length === 0 && (
                <TableRow>
                  <TableCell colSpan={columns} className="py-10 text-center text-muted-foreground">
                    {search ? `No students match “${search}”.` : 'No students yet.'}
                  </TableCell>
                </TableRow>
              )}

              {students.data?.results.map((student) => (
                <TableRow key={student.id}>
                  <TableCell className="pl-4 tabular-nums">{student.roll_number ?? '—'}</TableCell>
                  <TableCell className="font-mono text-xs">{student.admission_number}</TableCell>
                  <TableCell className="font-medium">
                    {student.full_name}
                    {section === '' && student.section ? (
                      <div className="text-xs font-normal text-muted-foreground">
                        {classLabel.get(student.section)}
                      </div>
                    ) : null}
                  </TableCell>
                  <TableCell className="hidden md:table-cell">
                    {student.guardian_name || '—'}
                  </TableCell>
                  {!isTeacher && (
                    <TableCell className="hidden tabular-nums md:table-cell">
                      {student.guardian_phone || '—'}
                    </TableCell>
                  )}
                  <TableCell className="pr-4 text-right">
                    <Badge variant={student.is_active ? 'secondary' : 'outline'}>
                      {student.is_active ? 'Active' : 'Left'}
                    </Badge>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {total > PAGE_SIZE && (
        <div className="flex items-center justify-end gap-2 text-sm">
          <span className="text-muted-foreground">
            Page {page} of {pageCount}
          </span>
          <Button
            variant="outline"
            size="icon-sm"
            aria-label="Previous page"
            disabled={page <= 1 || students.isFetching}
            onClick={() => setPage((p) => p - 1)}
          >
            <ChevronLeft />
          </Button>
          <Button
            variant="outline"
            size="icon-sm"
            aria-label="Next page"
            disabled={page >= pageCount || students.isFetching}
            onClick={() => setPage((p) => p + 1)}
          >
            <ChevronRight />
          </Button>
        </div>
      )}
    </div>
  )
}
