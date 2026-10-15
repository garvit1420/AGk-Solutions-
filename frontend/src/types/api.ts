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

export type Severity = 'blocker' | 'warning' | 'info'

export interface Term {
  id: number
  name: string
  scheme: string
  weight_percent: string
  starts_on: string | null
  exam_count: number
}

export interface TermList {
  default: number | null
  results: Term[]
}

export interface DashboardData {
  term: { id: number; name: string; academic_year: string }
  students: number
  sections: number
  fees: { due: string; collected: string; percent_collected: string }
  eligibility: {
    computed: number
    eligible: number
    blocked: number
    withheld: number
    overridden: number
  }
  exams: { total: number; uploaded: number }
  validation: {
    last_run: string | null
    open_blockers: number
    open_warnings: number
    open_info: number
    closed: number
  }
  results: { draft: number; published: number; withheld: number }
  charts: {
    grades: { grade: string; count: number }[]
    class_averages: { class_number: number; average: string }[]
    findings_by_rule: { code: string; title: string; severity: Severity; count: number }[]
    promotion: Partial<Record<Promotion, number>>
  }
}

export type EligibilityDecision = 'eligible' | 'blocked' | 'result_withheld'

export interface FeeRow {
  enrolment_id: number
  student: string
  admission_number: string
  section: string
  roll_number: number
  guardian_email: string
  due: string
  paid: string
  outstanding: string
  eligibility_id: number | null
  decision: EligibilityDecision | null
  decision_label: string
  overridden: boolean
  override_reason: string
  overridden_by: string | null
}

export interface FeeStatus {
  term: number
  totals: { due: string; paid: string; students_with_dues: number }
  counts: {
    eligible: number
    blocked: number
    result_withheld: number
    overridden: number
    not_computed: number
  }
  results: FeeRow[]
}

export interface ExamRow {
  id: number
  subject: string
  subject_code: string
  component: string
  max_marks: string
  section_id: number
  section: string
  class_number: number
  held_on: string | null
  status: string
  status_label: string
  teacher: string | null
  enrolled: number
  attendance_count: number
  marks_count: number
  can_edit: boolean
}

export type Presence = 'present' | 'absent' | 'exempted' | 'not_eligible'

export interface SheetRow {
  enrolment_id: number
  roll_number: number
  admission_number: string
  student_name: string
  presence: Presence | null
  is_absent: boolean
  marks_obtained: string | null
  has_mark_entry: boolean
}

export interface ExamSheet {
  exam: {
    id: number
    subject: string
    component: string
    term: string
    term_id: number
    section: string
    max_marks: string
    status: string
    status_label: string
    locked: boolean
    can_edit: boolean
  }
  rows: SheetRow[]
}

export interface UploadError {
  row: number
  column: string
  message: string
}

export interface UploadResponse {
  batch?: number
  status?: string
  rows_total?: number
  rows_imported?: number
  errors?: UploadError[]
  detail?: string
  unapplied_amount?: string
}

export interface ValidationRunInfo {
  id: number
  started_at: string
  finished_at: string | null
  triggered_by: string | null
  rules_executed: number
  records_checked: number
  blocker_count: number
  warning_count: number
  info_count: number
}

export interface ValidationSummary {
  term: number
  last_run: ValidationRunInfo | null
  open: { blocker: number; warning: number; info: number }
  by_status: Record<string, number>
  by_rule: {
    code: string
    title: string
    category: string
    severity: Severity
    open: number
    closed: number
  }[]
  ready_to_publish: boolean
}

export type DiscrepancyStatus = 'open' | 'resolved' | 'acknowledged' | 'dismissed'

export interface DiscrepancyRow {
  id: number
  rule_code: string
  rule_title: string
  severity: Severity
  status: DiscrepancyStatus
  status_label: string
  message: string
  details: Record<string, unknown>
  section: string | null
  student: string | null
  enrolment_id: number | null
  exam_id: number | null
  exam: string | null
  responsible_teacher: string | null
  resolution_note: string
  resolved_by: string | null
  resolved_at: string | null
}

export interface DemoCheck {
  available: boolean
  validated?: boolean
  planted?: number
  found?: number
  extra?: number
  per_rule?: { rule: string; title: string; planted: number; found: number }[]
  missed?: { rule: string; description: string }[]
}

export interface PendingTeacher {
  teacher_id: number | null
  teacher: string
  phone: string
  exams: {
    id: number
    label: string
    enrolled: number
    attendance_count: number
    marks_count: number
  }[]
}

export type ResultStatus = 'draft' | 'published' | 'withheld'

export interface ResultRow {
  id: number
  student: string
  admission_number: string
  section: string
  roll_number: number
  total_obtained: string
  total_max: string
  percent: string
  grade: string
  outcome: 'pass' | 'fail' | 'incomplete'
  subjects_failed: number
  attendance_percent: string | null
  status: ResultStatus
  withheld_reason: string
}

export interface ResultList {
  term: number
  counts: Partial<Record<ResultStatus, number>>
  results: ResultRow[]
}

export interface ReportCard {
  school: {
    name: string
    address: string
    city: string
    state: string
    board: string
    contact_phone: string
    contact_email: string
  }
  academic_year: string
  term: string
  student: {
    name: string
    admission_number: string
    date_of_birth: string | null
    guardian_name: string
    section: string
    roll_number: number
  }
  class_teacher: string | null
  subjects: {
    subject: string
    marks_obtained: string | null
    marks_max: string
    percent: string | null
    grade: string
    is_pass: boolean
    was_absent: boolean
  }[]
  total_obtained: string
  total_max: string
  percent: string
  grade: string
  outcome: 'pass' | 'fail' | 'incomplete'
  rank_in_section: number | null
  section_size: number
  attendance_percent: string | null
  remark: string
  status: ResultStatus
  withheld_reason: string
  published_at: string | null
  grade_scale: { grade: string; min: string; max: string }[]
}

export interface PtmSheet {
  school: string
  section: string
  class_teacher: string | null
  term: string
  minimum_attendance_percent: string
  rows: {
    roll_number: number
    student: string
    guardian_name: string
    guardian_phone: string
    days_present: number | null
    working_days: number | null
    attendance_percent: string | null
    low_attendance: boolean
    result_percent: string | null
    grade: string | null
    outcome: string | null
    subjects_failed: number | null
  }[]
}

export interface AdmitCards {
  school: string
  board: string
  section: string
  term: string
  academic_year: string
  timetable: { subject: string; component: string; max_marks: string; held_on: string | null }[]
  cards: {
    roll_number: number
    student: string
    admission_number: string
    guardian_name: string
    date_of_birth: string | null
    eligibility_computed: boolean
  }[]
  blocked: {
    roll_number: number
    student: string
    admission_number: string
    reason: string
  }[]
}

export type Promotion = 'promoted' | 'compartment' | 'detained' | 'incomplete'

export interface TermWeight {
  id: number
  name: string
  weight_percent: string
}

export interface AnnualRow {
  id: number
  student: string
  admission_number: string
  section: string
  roll_number: number
  percent: string
  grade: string
  subjects_failed: number
  promotion: Promotion
  promotion_label: string
  promotion_note: string
  attendance_percent: string | null
  status: ResultStatus
  withheld_reason: string
}

export interface AnnualList {
  scheme: { id: number; name: string }
  rules: { no_detention_up_to_class: number; compartment_max_subjects: number; passing_percent: string }
  terms: TermWeight[]
  counts: {
    status: Partial<Record<ResultStatus, number>>
    promotion: Partial<Record<Promotion, number>>
  }
  results: AnnualRow[]
}

export interface AnnualReportCard {
  school: ReportCard['school']
  academic_year: string
  terms: TermWeight[]
  student: ReportCard['student']
  class_teacher: string | null
  subjects: {
    subject: string
    term_percents: (string | null)[]
    percent: string
    grade: string
    is_pass: boolean
  }[]
  percent: string
  grade: string
  subjects_failed: number
  promotion: Promotion
  promotion_label: string
  promotion_note: string
  rank_in_section: number | null
  section_size: number
  attendance_percent: string | null
  passing_percent: string
  status: ResultStatus
  withheld_reason: string
  published_at: string | null
  grade_scale: ReportCard['grade_scale']
}
