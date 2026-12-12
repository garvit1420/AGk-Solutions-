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

export type AnalysisStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled'

export interface AnalysisSummary {
  id: number
  subject: number
  subject_name: string
  status: AnalysisStatus
  step: string
  error: string
  created_at: string
  finished_at: string | null
}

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
  }[]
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

export interface AnalysisDetail extends AnalysisSummary {
  steps: { seq: number; name: string; status: 'running' | 'done' | 'failed' }[]
  result_json: AnalysisResult | null
}

export interface Weakness {
  subject: number
  subject_name: string
  topic: string
  times_seen: number
  last_seen_at: string
}
