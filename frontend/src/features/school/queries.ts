import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api'
import type { ClassLevel, Paginated, Section, Student, StudentClass } from '@/types/api'

export function useClassLevels() {
  return useQuery({
    queryKey: ['class-levels'],
    queryFn: ({ signal }) => apiFetch<Paginated<ClassLevel>>('/class-levels/', { signal }),
  })
}

export function useSections() {
  return useQuery({
    queryKey: ['sections'],
    queryFn: ({ signal }) =>
      apiFetch<Paginated<Section>>('/sections/', { signal, query: { page_size: 200 } }),
  })
}

interface StudentFilters {
  search: string
  page: number
  /** One class's section id; empty means every class the user may see. */
  section: string
  enabled?: boolean
}

export function useStudentClasses() {
  return useQuery({
    queryKey: ['student-classes'],
    queryFn: ({ signal }) => apiFetch<StudentClass[]>('/students/classes/', { signal }),
  })
}

export function useStudents({ search, page, section, enabled = true }: StudentFilters) {
  return useQuery({
    queryKey: ['students', { search, page, section }],
    enabled,
    queryFn: ({ signal }) =>
      apiFetch<Paginated<Student>>('/students/', { signal, query: { search, page, section } }),
    // Keeps the current page on screen while the next one loads, so the table
    // does not flash empty on every keystroke or page change.
    placeholderData: keepPreviousData,
  })
}
