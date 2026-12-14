import { useTerm } from '@/features/term/termContext'
import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api'
import type { ClassLevel, Paginated, Section, Student, StudentClass } from '@/types/api'

export function useClassLevels() {
  return useQuery({
    queryKey: ['class-levels'],
    queryFn: ({ signal }) => apiFetch<Paginated<ClassLevel>>('/class-levels/', { signal }),
  })
}

/** The sections that sit exams in the term chosen at the top of the screen. */
export function useSections() {
  const { termId } = useTerm()
  return useQuery({
    queryKey: ['sections', termId],
    queryFn: ({ signal }) =>
      apiFetch<Paginated<Section>>('/sections/', { signal, query: { page_size: 200, term: termId } }),
  })
}

interface StudentFilters {
  search: string
  page: number
  /** One class's section id; empty means every class the user may see. */
  section: string
  /** A semester number and a branch (section name); empty means all of them. */
  semester?: string
  branch?: string
  enabled?: boolean
}

export function useStudentClasses() {
  return useQuery({
    queryKey: ['student-classes'],
    queryFn: ({ signal }) => apiFetch<StudentClass[]>('/students/classes/', { signal }),
  })
}

export function useStudents({ search, page, section, semester = '', branch = '', enabled = true }: StudentFilters) {
  return useQuery({
    queryKey: ['students', { search, page, section, semester, branch }],
    enabled,
    queryFn: ({ signal }) =>
      apiFetch<Paginated<Student>>('/students/', { signal, query: { search, page, section, semester, branch } }),
    // Keeps the current page on screen while the next one loads, so the table
    // does not flash empty on every keystroke or page change.
    placeholderData: keepPreviousData,
  })
}
