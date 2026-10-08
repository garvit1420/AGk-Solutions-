// Shapes returned by the Django API. Keys mirror the server's snake_case.

export type Role =
  | 'principal'
  | 'admin'
  | 'accountant'
  | 'class_teacher'
  | 'subject_teacher'
  | 'parent'

export interface SchoolSummary {
  id: number
  name: string
  code: string
  board: string
}

export interface SessionUser {
  id: number
  username: string
  full_name: string
  role: Role | ''
  role_label: string
  must_change_password: boolean
  is_superuser: boolean
  school: SchoolSummary | null
}

export type Session = { authenticated: false } | { authenticated: true; user: SessionUser }

export interface Paginated<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

export interface ClassLevel {
  id: number
  number: number
  name: string
  section_count: number
}

export interface Section {
  id: number
  name: string
  class_level: number
  class_name: string
  class_number: number
  class_teacher: number | null
  class_teacher_name: string | null
  room_number: string
  student_count: number
}

export interface Student {
  id: number
  admission_number: string
  first_name: string
  last_name: string
  full_name: string
  date_of_birth: string | null
  gender: 'male' | 'female' | 'other' | ''
  guardian_name: string
  guardian_phone: string
  guardian_email: string
  is_active: boolean
}
