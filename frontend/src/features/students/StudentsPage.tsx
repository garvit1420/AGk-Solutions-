import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { ChevronLeft, ChevronRight, Download, Search, Upload, UserPlus, X } from 'lucide-react'

import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Select, SuccessAlert } from '@/components/common'
import { UploadBox } from '@/components/UploadBox'
import { StudentLoginsPanel } from './StudentLoginsPanel'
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
export function StudentsPage() {
  const user = useCurrentUser()
  const term = user.term_label
  const queryClient = useQueryClient()
  // Only the principal may add students.
  const canAdd = user.role === 'principal'
  const columns = 6
  const [notice, setNotice] = useState<string | null>(null)
  const [searchInput, setSearchInput] = useState('')
  const [page, setPage] = useState(1)
  const search = useDebouncedValue(searchInput.trim())

  const [panelOpen, setPanelOpen] = useState(false)
  const classes = useStudentClasses()
  const [params, setParams] = useSearchParams()
  const semester = params.get('semester') ?? ''
  const branch = params.get('branch') ?? ''
  const semesters = [...new Set((classes.data ?? []).map((c) => c.semester))].sort((a, b) => a - b)
  const branches = [...new Set((classes.data ?? []).map((c) => c.branch))].sort()
  const classLabel = new Map((classes.data ?? []).map((c) => [c.id, c.label]))
  const students = useStudents({ search, page, section: '', semester, branch })

  function pick(next: { semester: string; branch: string }) {
    setParams(Object.fromEntries(Object.entries(next).filter(([, value]) => value)), { replace: true })
    setPage(1)
  }
  const chosen = [semester && `${term} ${semester}`, branch].filter(Boolean).join(' - ')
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
            {students.data ? `${total.toLocaleString('en-IN')} ${chosen ? `in ${chosen}` : 'on record'}` : 'Loading…'}
          </p>
        </div>
        {canAdd && (
          <Button variant={panelOpen ? 'secondary' : 'default'} aria-expanded={panelOpen} onClick={() => setPanelOpen((v) => !v)}>
            {panelOpen ? <X aria-hidden /> : <UserPlus aria-hidden />}
            {panelOpen ? 'Close' : 'Add students & logins'}
          </Button>
        )}
      </div>

      <Card className="py-4">
        <CardContent className="flex flex-wrap items-end gap-3">
          <label className="grid w-full gap-1 text-sm sm:w-48">
            {term}
            <Select value={semester} onChange={(e) => pick({ semester: e.target.value, branch })}>
              <option value="">All {term.toLowerCase()}s</option>
              {semesters.map((n) => (
                <option key={n} value={n}>
                  {term} {n}
                </option>
              ))}
            </Select>
          </label>
          <label className="grid w-full gap-1 text-sm sm:w-48">
            Branch
            <Select value={branch} onChange={(e) => pick({ semester, branch: e.target.value })}>
              <option value="">All branches</option>
              {branches.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </Select>
          </label>
          <div className="relative w-full sm:ml-auto sm:w-72">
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
        </CardContent>
      </Card>

      {canAdd && panelOpen && (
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
      {canAdd && panelOpen && <StudentLoginsPanel />}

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
                <TableHead className="hidden md:table-cell">Phone</TableHead>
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
                    {!(semester && branch) && student.section ? (
                      <div className="text-xs font-normal text-muted-foreground">
                        {classLabel.get(student.section)}
                      </div>
                    ) : null}
                  </TableCell>
                  <TableCell className="hidden md:table-cell">
                    {student.guardian_name || '—'}
                  </TableCell>
                  <TableCell className="hidden tabular-nums md:table-cell">
                      {student.guardian_phone || '—'}
                    </TableCell>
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
