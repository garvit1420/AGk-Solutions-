import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api'
import type { ClassLevel, Paginated, Section, Student } from '@/types/api'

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
}

export function useStudents({ search, page }: StudentFilters) {
  return useQuery({
    queryKey: ['students', { search, page }],
    queryFn: ({ signal }) =>
      apiFetch<Paginated<Student>>('/students/', { signal, query: { search, page } }),
    // Keeps the current page on screen while the next one loads, so the table
    // does not flash empty on every keystroke or page change.
    placeholderData: keepPreviousData,
  })
}
