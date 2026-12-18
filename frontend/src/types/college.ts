// Shapes returned by the college-model endpoints.

export interface Paper {
  id: number
  subject: string
  subject_code: string
  exam_name: string
  term_id: number
  term: string
  section: string
  max_marks: string
  exam_date: string | null
  ai_analysis: boolean
  locked: boolean
  students?: number
  marked?: number
}

export interface RosterRow {
  student_id: number
  roll_no: number
  admission_no: string
  name: string
  mark_id: number | null
  marks: string | null
  revisions: number
  updated_at: string | null
}

export interface Roster {
  paper: Paper
  rows: RosterRow[]
}

export interface MarkRevision {
  old_marks: string | null
  new_marks: string | null
  reason: string
  changed_by: string | null
  changed_at: string
}

export interface TeacherResult {
  id: number
  name: string
  roll_no: number
  section: string
  total: string
  max_total: string
  percentage: string
  grade: string
  dept_rank: number | null
  college_rank: number | null
  missing_papers: number
  status: string
  stale: boolean
  feedback: string
  feedback_edited: boolean
}

export interface TeacherResults {
  term: number | null
  terms: { id: number; name: string }[]
  results: TeacherResult[]
}

export interface Topper {
  marks: number
  max: number
  percentage: number
}

export interface SubjectStats {
  subject_id: number
  subject: string
  marks: number
  max: number
  percentage: number
  mean: number
  std_dev: number
  variance: number
  topper_marks: number
  topper_max: number
  dept_rank: number
  percentile: number
}

export interface MyStats {
  term: { id: number; name: string }
  stale: boolean
  overall: {
    percentage: number
    total: number
    max_total: number
    grade: string
    missing_papers: number
    dept_rank: number
    dept_size: number
    college_rank: number
    college_size: number
    percentile: number
    mean: number
    std_dev: number
    variance: number
    z_score: number
  }
  topper: { college: Topper; department: Topper | null }
  subjects: SubjectStats[]
  distribution: { bins: number[]; counts: number[]; you_bin: number }
  feedback: string
}

export interface MySubject {
  id: number
  code: string
  name: string
}

export interface MySubjectDetail {
  subject: MySubject
  term: { id: number; name: string }
  papers: { id: number; exam_name: string; exam_date: string | null; max_marks: number; marks: number | null }[]
}

export type AnalysisStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled' | 'released'

export interface AnalysisResult {
  summary: string
  questions: {
    no: string
    topic: string
    max_marks: number | null
    est_marks: number | null
    verdict: 'correct' | 'partial' | 'incorrect' | 'unanswered'
    issue: string
    fix: string
    // The next four are missing from analyses made before marks were checked.
    question?: string
    answer?: string
    unsure?: boolean
    /** The teacher's marks, once approved. */
    awarded?: number
  }[]
  // Missing from analyses made before this was asked for.
  went_well?: { topic: string; detail: string }[]
  gaps?: { topic: string; missing: string }[]
  topics: { name: string; strength: 'strong' | 'ok' | 'weak'; evidence: string[] }[]
  improvement_areas: {
    topic: string
    why: string
    what_to_practice: string
    priority: number
    repeated: boolean
  }[]
  confidence: 'low' | 'medium' | 'high'
  limitations: string[]
}

export interface Weakness {
  subject: number
  subject_name: string
  topic: string
  times_seen: number
  last_seen_at: string
}

export interface BatchRow {
  id: number
  status: 'running' | 'done' | 'cancelled'
  total: number
  done: number
  failed: number
  created_at: string
}

export interface BatchItem {
  id: number
  student: string
  roll_no: number | null
  status: AnalysisStatus
  step: string
  error: string
  marks_approved: string | null
}

export interface BatchDetail extends BatchRow {
  paper_id: number
  items: BatchItem[]
}

export interface AnalysisReview extends BatchItem {
  batch_id: number
  teacher_note: string
  edited: boolean
  released_at: string | null
  result_json: AnalysisResult | null
  exam_name: string
  exam_max: string
  /** What the marks register holds now, "AB", or null. */
  current_mark: string | null
  /** Null once the scanned sheet is no longer stored. */
  sheet_mime: string | null
  uploads: {
    kind: 'question_paper' | 'answer_sheet'
    name: string
    /** Null once the file is no longer stored. */
    mime: string | null
    text: string
    /** The teacher saw, and may have corrected, the text before sending it. */
    reviewed: boolean
  }[]
  syllabus: string
  instructions: string
}

export interface FeedbackRow {
  id: number
  subject: number
  subject_name: string
  exam_name: string
  released_at: string
}

export interface FeedbackDetail extends FeedbackRow {
  result_json: AnalysisResult
  teacher_note: string
  edited: boolean
}

export interface AssistantMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  created_at: string
}

export interface AssistantHistory {
  results: AssistantMessage[]
  limit: number
  remaining: number
  ai_active: boolean
}
