// Shapes returned by the student portal endpoints.

export type SubjectStatus = 'pass' | 'backlog' | 'incomplete'

export interface SemesterSummary {
  semester: number
  status: SubjectStatus
  sgpa: number | null
  published: boolean
}

export interface TabulationRow {
  id: number
  subject_id: number
  code: string
  subject: string
  internal: number | null
  external: number | null
  practical: number | null
  // Mark in each paper by its name; "AB" for absent.
  papers: Record<string, number | 'AB' | null>
  total: number | null
  max: number
  grade: string
  grade_point: number | null
  // On the marks so far, while some papers are still to be entered.
  expected_grade: string
  expected_grade_point: number | null
  credits: number
  status: SubjectStatus
  attempt: number
  query_open_until: string | null
}

export interface Tabulation {
  semester: number
  published: boolean
  stale: boolean
  status: SubjectStatus
  sgpa: number | null
  cgpa: number | null
  credits_total: number
  credits_earned: number
  papers: { name: string; max: number }[]
  subjects: TabulationRow[]
  backlogs: { subject_id: number; code: string; subject: string; semester: number; attempts: number }[]
}

export interface FeeDemandRow {
  id: number
  label: string
  due_date: string
  amount: string
  outstanding: string
  status: 'paid' | 'partial' | 'unpaid' | 'overdue'
}

export interface MyFees {
  outstanding_paise: number
  allow_partial: boolean
  demands: FeeDemandRow[]
  receipts: import('./api').Receipt[]
  gateway: { name: string; simulated: boolean; key_id: string; is_test: boolean }
}

export type QueryKind = 'discrepancy' | 'reevaluation' | 'copy_view' | 'profile_correction'
export type QueryStatus = 'submitted' | 'under_review' | 'resolved' | 'rejected' | 'withdrawn'

export interface QueryRow {
  id: number
  kind: QueryKind
  kind_label: string
  category: string
  category_label: string
  status: QueryStatus
  status_label: string
  subject: string | null
  subject_code: string | null
  semester: number | null
  awaiting_payment: boolean
  created_at: string
  updated_at: string
}

export interface QueryOptions {
  categories: Record<QueryKind, Record<string, string>>
  copy_view_enabled: boolean
  reevaluation_fee_paise: number
  window_days: number
}

export interface QueryDetail extends QueryRow {
  description: string
  reviewer_remark: string
  resolved_at: string | null
  proofs: { id: number; name: string; mime: string; size: number }[]
  events: { from: string; to: QueryStatus; remark: string; at: string; by: string }[]
}

export interface MyQueryDetail extends QueryDetail {
  checkout: import('@/lib/razorpay').CheckoutOrder | null
  copies: { id: number; paper: string; pages: number; expires_at: string }[]
}

export interface ReviewQuery extends QueryDetail {
  student: { name: string; roll_no: number | null; admission_number: string }
  papers: { id: number; name: string; max_marks: number; marks: number | null; absent: boolean }[]
  next_statuses: QueryStatus[]
  can_correct_marks: boolean
  triage: { category: string; summary: string; likely_duplicate: boolean } | null
}

export interface Profile {
  name: string
  roll_number: number | null
  section: string | null
  enrollment_no: string
  admission_number: string
  department: string | null
  semester: number | null
  photo_url: string | null
}
