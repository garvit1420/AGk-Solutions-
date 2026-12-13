import { useEffect } from 'react'
import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Printer } from 'lucide-react'
import { useNavigate, useParams, useSearchParams } from 'react-router'

import { ErrorAlert } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useCurrentUser } from '@/features/auth/currentUser'
import { apiFetch } from '@/lib/api'
import { formatDate } from '@/lib/format'
import type { AdmitCards, AnnualReportCard, PtmSheet, ReportCard } from '@/types/api'

/** A printable A4 page. The toolbar is hidden when printing. */
function PrintFrame({ title, children }: { title: string; children: ReactNode }) {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const download = params.get('download') === '1'
  // "Download PDF" opens this page with ?download=1: the browser's print
  // dialog appears once the card is on screen, where "Save as PDF" is offered.
  useEffect(() => {
    if (!download) return
    const timer = window.setTimeout(() => window.print(), 400)
    return () => window.clearTimeout(timer)
  }, [download])
  return (
    <div className="min-h-svh bg-muted/40 print:bg-white">
      <div className="sticky top-0 z-10 flex items-center gap-2 border-b bg-background px-4 py-2 print:hidden">
        <Button variant="ghost" size="sm" onClick={() => navigate(-1)}>
          <ArrowLeft aria-hidden /> Back
        </Button>
        <span className="text-sm font-medium">{title}</span>
        <Button size="sm" className="ml-auto" onClick={() => window.print()}>
          <Printer aria-hidden /> Print / Download PDF
        </Button>
      </div>
      <div className="mx-auto max-w-[210mm] p-4 print:max-w-none print:p-0">{children}</div>
    </div>
  )
}

function Sheet({ children, breakAfter }: { children: ReactNode; breakAfter?: boolean }) {
  return (
    <section
      className={`mb-4 bg-white p-8 text-print text-black shadow-sm print:mb-0 print:shadow-none ${breakAfter ? 'print:break-after-page' : ''}`}
    >
      {children}
    </section>
  )
}

const cell = 'border border-neutral-400 px-2 py-1'

export function ReportCardPage() {
  const { attendance } = useCurrentUser().features
  const { resultId } = useParams()
  // A parent is served by the endpoint that only returns their own child's published card.
  const role = useCurrentUser().role
  const isParent = role === 'parent' || role === 'student'
  const card = useQuery({
    queryKey: ['report-card', resultId],
    queryFn: ({ signal }) =>
      apiFetch<ReportCard>(isParent ? `/parent/report-card/term/${resultId}/` : `/results/${resultId}/report-card/`, {
        signal,
      }),
  })
  if (card.isPending) return <Skeleton className="m-4 h-[80vh]" />
  if (card.isError) return <div className="p-4"><ErrorAlert error={card.error} fallback="Could not load this report card." /></div>
  const c = card.data

  return (
    <PrintFrame title={`Report card: ${c.student.name}`}>
      <Sheet>
        {c.status !== 'published' && (
          <div className="mb-4 border-2 border-dashed border-red-500 p-2 text-center font-semibold text-red-600">
            {c.status === 'withheld'
              ? `WITHHELD: ${c.withheld_reason}`
              : 'DRAFT: not yet published. Not valid as an official result.'}
          </div>
        )}
        <header className="border-b-2 border-black pb-3 text-center">
          <h1 className="text-2xl font-bold uppercase tracking-wide">{c.school.name}</h1>
          <p>
            {[c.school.address, c.school.city, c.school.state].filter(Boolean).join(', ')}
          </p>
          <p className="text-xs">
            Affiliated to {c.school.board} · {c.school.contact_phone} · {c.school.contact_email}
          </p>
          <h2 className="mt-2 text-lg font-semibold">
            Report Card · {c.term} · Session {c.academic_year}
          </h2>
        </header>

        <table className="mt-4 w-full">
          <tbody>
            <tr>
              <td className="py-0.5 font-semibold">Student</td>
              <td>{c.student.name}</td>
              <td className="font-semibold">Admission No.</td>
              <td>{c.student.admission_number}</td>
            </tr>
            <tr>
              <td className="py-0.5 font-semibold">Class & Section</td>
              <td>{c.student.section}</td>
              <td className="font-semibold">Roll No.</td>
              <td>{c.student.roll_number}</td>
            </tr>
            <tr>
              <td className="py-0.5 font-semibold">Parent / Guardian</td>
              <td>{c.student.guardian_name}</td>
              <td className="font-semibold">Date of Birth</td>
              <td>{formatDate(c.student.date_of_birth)}</td>
            </tr>
          </tbody>
        </table>

        <table className="mt-4 w-full border-collapse">
          <thead>
            <tr className="bg-neutral-100">
              <th className={`${cell} text-left`}>Subject</th>
              <th className={cell}>Marks Obtained</th>
              <th className={cell}>Maximum</th>
              <th className={cell}>%</th>
              <th className={cell}>Grade</th>
            </tr>
          </thead>
          <tbody>
            {c.subjects.map((s) => (
              <tr key={s.subject}>
                <td className={cell}>{s.subject}</td>
                <td className={`${cell} text-center`}>
                  {s.was_absent ? 'AB' : s.marks_obtained !== null ? Number(s.marks_obtained) : '—'}
                </td>
                <td className={`${cell} text-center`}>{Number(s.marks_max)}</td>
                <td className={`${cell} text-center`}>{s.percent ?? '—'}</td>
                <td className={`${cell} text-center font-semibold ${s.is_pass ? '' : 'text-red-600'}`}>{s.grade}</td>
              </tr>
            ))}
            <tr className="bg-neutral-100 font-semibold">
              <td className={cell}>Total</td>
              <td className={`${cell} text-center`}>{Number(c.total_obtained)}</td>
              <td className={`${cell} text-center`}>{Number(c.total_max)}</td>
              <td className={`${cell} text-center`}>{c.percent}</td>
              <td className={`${cell} text-center`}>{c.grade}</td>
            </tr>
          </tbody>
        </table>

        <div className="mt-4 grid grid-cols-3 gap-2">
          <div className={cell}>
            <div className="text-xs">Result</div>
            <div className="font-semibold uppercase">{c.outcome}</div>
          </div>
          <div className={cell}>
            <div className="text-xs">Rank in section</div>
            <div className="font-semibold">{c.rank_in_section ? `${c.rank_in_section} of ${c.section_size}` : '—'}</div>
          </div>
          {attendance && (
            <div className={cell}>
              <div className="text-xs">Attendance</div>
              <div className="font-semibold">{c.attendance_percent ? `${c.attendance_percent}%` : '—'}</div>
            </div>
          )}
        </div>

        <div className={`${cell} mt-4 min-h-14`}>
          <div className="text-xs">Class teacher's remark</div>
          <div>{c.remark || ' '}</div>
        </div>

        <div className="mt-4">
          <div className="text-xs font-semibold">Grading scale</div>
          <div className="mt-1 flex flex-wrap gap-x-4 text-xs">
            {c.grade_scale.map((g) => (
              <span key={g.grade}>
                {g.grade}: {Number(g.min)}–{Number(g.max)}%
              </span>
            ))}
          </div>
        </div>

        <footer className="mt-14 grid grid-cols-3 text-center text-xs">
          <div className="mx-4 border-t border-black pt-1">Class Teacher{c.class_teacher ? ` (${c.class_teacher})` : ''}</div>
          <div className="mx-4 border-t border-black pt-1">Parent / Guardian</div>
          <div className="mx-4 border-t border-black pt-1">Principal</div>
        </footer>
        {c.published_at && (
          <p className="mt-6 text-center text-micro text-neutral-500">Published {formatDate(c.published_at)}</p>
        )}
      </Sheet>
    </PrintFrame>
  )
}

export function PtmSheetPage() {
  const { attendance } = useCurrentUser().features
  const [params] = useSearchParams()
  const query = { term: params.get('term') ?? '', section: params.get('section') ?? '' }
  const ptm = useQuery({
    queryKey: ['ptm', query],
    queryFn: ({ signal }) => apiFetch<PtmSheet>('/results/ptm/', { signal, query }),
  })
  if (ptm.isPending) return <Skeleton className="m-4 h-[80vh]" />
  if (ptm.isError) return <div className="p-4"><ErrorAlert error={ptm.error} fallback="Could not load the PTM sheet." /></div>
  const p = ptm.data
  const low = p.rows.filter((r) => r.low_attendance).length

  return (
    <PrintFrame title={`PTM sheet: ${p.section}`}>
      <Sheet>
        <header className="text-center">
          <h1 className="text-xl font-bold">{p.school}</h1>
          <h2 className="font-semibold">
            Parent–Teacher Meeting · {p.section} · {p.term}
          </h2>
          <p className="text-xs">
            Class teacher: {p.class_teacher ?? '—'}
            {attendance &&
              ` · Minimum attendance ${Number(p.minimum_attendance_percent)}% · ${low} student(s) below minimum`}
          </p>
        </header>
        <table className="mt-4 w-full border-collapse text-xs">
          <thead>
            <tr className="bg-neutral-100">
              <th className={cell}>Roll</th>
              <th className={`${cell} text-left`}>Student</th>
              <th className={`${cell} text-left`}>Parent / Guardian</th>
              <th className={cell}>Phone</th>
              {attendance && <th className={cell}>Attendance</th>}
              <th className={cell}>Result %</th>
              <th className={cell}>Grade</th>
              <th className={`${cell} w-40`}>Parent's signature / remarks</th>
            </tr>
          </thead>
          <tbody>
            {p.rows.map((r) => (
              <tr key={r.roll_number} className={r.low_attendance ? 'bg-red-50' : ''}>
                <td className={`${cell} text-center`}>{r.roll_number}</td>
                <td className={cell}>{r.student}</td>
                <td className={cell}>{r.guardian_name}</td>
                <td className={`${cell} text-center`}>{r.guardian_phone}</td>
                {attendance && (
                  <td className={`${cell} text-center ${r.low_attendance ? 'font-semibold text-red-700' : ''}`}>
                    {r.attendance_percent ? `${r.attendance_percent}% (${r.days_present}/${r.working_days})` : '—'}
                    {r.low_attendance && ' ⚠'}
                  </td>
                )}
                <td className={`${cell} text-center`}>{r.result_percent ?? '—'}</td>
                <td className={`${cell} text-center`}>{r.grade ?? '—'}</td>
                <td className={cell} />
              </tr>
            ))}
          </tbody>
        </table>
      </Sheet>
    </PrintFrame>
  )
}

export function AdmitCardsPage() {
  const [params] = useSearchParams()
  const query = { term: params.get('term') ?? '', section: params.get('section') ?? '' }
  const admit = useQuery({
    queryKey: ['admit-cards', query],
    queryFn: ({ signal }) => apiFetch<AdmitCards>('/results/admit-cards/', { signal, query }),
  })
  if (admit.isPending) return <Skeleton className="m-4 h-[80vh]" />
  if (admit.isError) return <div className="p-4"><ErrorAlert error={admit.error} fallback="Could not load admit cards." /></div>
  const a = admit.data

  return (
    <PrintFrame title={`Admit cards: ${a.section} (${a.cards.length})`}>
      {a.blocked.length > 0 && (
        <div className="mb-4 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 print:hidden">
          <b>{a.blocked.length} student(s) have no admit card</b> because fees are pending:{' '}
          {a.blocked.map((b) => `${b.student} (Roll ${b.roll_number})`).join(', ')}.
        </div>
      )}
      {a.cards.map((c, index) => (
        <Sheet key={c.roll_number} breakAfter={index < a.cards.length - 1}>
          <header className="border-b-2 border-black pb-2 text-center">
            <h1 className="text-xl font-bold uppercase">{a.school}</h1>
            <p className="text-xs">{a.board}</p>
            <h2 className="mt-1 font-semibold">
              ADMIT CARD · {a.term} Examination · {a.academic_year}
            </h2>
          </header>
          <table className="mt-3 w-full">
            <tbody>
              <tr>
                <td className="py-0.5 font-semibold">Name</td>
                <td>{c.student}</td>
                <td className="font-semibold">Admission No.</td>
                <td>{c.admission_number}</td>
              </tr>
              <tr>
                <td className="py-0.5 font-semibold">Class & Section</td>
                <td>{a.section}</td>
                <td className="font-semibold">Roll No.</td>
                <td>{c.roll_number}</td>
              </tr>
              <tr>
                <td className="py-0.5 font-semibold">Parent / Guardian</td>
                <td>{c.guardian_name}</td>
                <td className="font-semibold">Date of Birth</td>
                <td>{formatDate(c.date_of_birth)}</td>
              </tr>
            </tbody>
          </table>
          <table className="mt-3 w-full border-collapse">
            <thead>
              <tr className="bg-neutral-100">
                <th className={cell}>Date</th>
                <th className={`${cell} text-left`}>Subject</th>
                <th className={`${cell} text-left`}>Paper</th>
                <th className={cell}>Max marks</th>
                <th className={cell}>Invigilator's sign</th>
              </tr>
            </thead>
            <tbody>
              {a.timetable.map((t) => (
                <tr key={`${t.subject}-${t.component}`}>
                  <td className={`${cell} text-center`}>{formatDate(t.held_on)}</td>
                  <td className={cell}>{t.subject}</td>
                  <td className={cell}>{t.component}</td>
                  <td className={`${cell} text-center`}>{Number(t.max_marks)}</td>
                  <td className={cell} />
                </tr>
              ))}
            </tbody>
          </table>
          <footer className="mt-12 grid grid-cols-2 text-center text-xs">
            <div className="mx-8 border-t border-black pt-1">Student's signature</div>
            <div className="mx-8 border-t border-black pt-1">Principal</div>
          </footer>
        </Sheet>
      ))}
    </PrintFrame>
  )
}

const PROMOTION_STYLE: Record<string, string> = {
  promoted: 'text-emerald-700',
  compartment: 'text-amber-700',
  detained: 'text-red-700',
  incomplete: 'text-neutral-600',
}

export function AnnualReportCardPage() {
  const { attendance } = useCurrentUser().features
  const { resultId } = useParams()
  const role = useCurrentUser().role
  const isParent = role === 'parent' || role === 'student'
  const card = useQuery({
    queryKey: ['annual-card', resultId],
    queryFn: ({ signal }) =>
      apiFetch<AnnualReportCard>(
        isParent ? `/parent/report-card/annual/${resultId}/` : `/results/annual/${resultId}/report-card/`,
        { signal },
      ),
  })
  if (card.isPending) return <Skeleton className="m-4 h-[80vh]" />
  if (card.isError)
    return (
      <div className="p-4">
        <ErrorAlert error={card.error} fallback="Could not load this report card." />
      </div>
    )
  const c = card.data

  return (
    <PrintFrame title={`Annual report card: ${c.student.name}`}>
      <Sheet>
        {c.status !== 'published' && (
          <div className="mb-4 border-2 border-dashed border-red-500 p-2 text-center font-semibold text-red-600">
            {c.status === 'withheld'
              ? `WITHHELD: ${c.withheld_reason}`
              : 'DRAFT: not yet published. Not valid as an official result.'}
          </div>
        )}
        <header className="border-b-2 border-black pb-3 text-center">
          <h1 className="text-2xl font-bold uppercase tracking-wide">{c.school.name}</h1>
          <p>{[c.school.address, c.school.city, c.school.state].filter(Boolean).join(', ')}</p>
          <p className="text-xs">
            Affiliated to {c.school.board} · {c.school.contact_phone} · {c.school.contact_email}
          </p>
          <h2 className="mt-2 text-lg font-semibold">Annual Report Card · Session {c.academic_year}</h2>
        </header>

        <table className="mt-4 w-full">
          <tbody>
            <tr>
              <td className="py-0.5 font-semibold">Student</td>
              <td>{c.student.name}</td>
              <td className="font-semibold">Admission No.</td>
              <td>{c.student.admission_number}</td>
            </tr>
            <tr>
              <td className="py-0.5 font-semibold">Class & Section</td>
              <td>{c.student.section}</td>
              <td className="font-semibold">Roll No.</td>
              <td>{c.student.roll_number}</td>
            </tr>
            <tr>
              <td className="py-0.5 font-semibold">Parent / Guardian</td>
              <td>{c.student.guardian_name}</td>
              <td className="font-semibold">Date of Birth</td>
              <td>{formatDate(c.student.date_of_birth)}</td>
            </tr>
          </tbody>
        </table>

        <table className="mt-4 w-full border-collapse">
          <thead>
            <tr className="bg-neutral-100">
              <th className={`${cell} text-left`}>Subject</th>
              {c.terms.map((t) => (
                <th key={t.id} className={cell}>
                  {t.name} %<div className="text-micro font-normal">weight {Number(t.weight_percent)}%</div>
                </th>
              ))}
              <th className={cell}>Annual %</th>
              <th className={cell}>Grade</th>
            </tr>
          </thead>
          <tbody>
            {c.subjects.map((s) => (
              <tr key={s.subject}>
                <td className={cell}>{s.subject}</td>
                {s.term_percents.map((p, i) => (
                  <td key={i} className={`${cell} text-center`}>
                    {p ?? '—'}
                  </td>
                ))}
                <td className={`${cell} text-center font-semibold`}>{s.percent}</td>
                <td className={`${cell} text-center font-semibold ${s.is_pass ? '' : 'text-red-600'}`}>{s.grade}</td>
              </tr>
            ))}
            <tr className="bg-neutral-100 font-semibold">
              <td className={cell} colSpan={c.terms.length + 1}>
                Overall
              </td>
              <td className={`${cell} text-center`}>{c.percent}</td>
              <td className={`${cell} text-center`}>{c.grade}</td>
            </tr>
          </tbody>
        </table>

        <div className="mt-4 grid grid-cols-3 gap-2">
          <div className={cell}>
            <div className="text-xs">Promotion</div>
            <div className={`font-semibold ${PROMOTION_STYLE[c.promotion] ?? ''}`}>{c.promotion_label}</div>
          </div>
          <div className={cell}>
            <div className="text-xs">Rank in section</div>
            <div className="font-semibold">
              {c.rank_in_section ? `${c.rank_in_section} of ${c.section_size}` : '—'}
            </div>
          </div>
          {attendance && (
            <div className={cell}>
              <div className="text-xs">Attendance (session)</div>
              <div className="font-semibold">{c.attendance_percent ? `${c.attendance_percent}%` : '—'}</div>
            </div>
          )}
        </div>
        {c.promotion_note && <p className={`${cell} mt-2`}>{c.promotion_note}</p>}

        <div className="mt-4">
          <div className="text-xs font-semibold">
            Grading scale (pass mark {Number(c.passing_percent)}% in each subject)
          </div>
          <div className="mt-1 flex flex-wrap gap-x-4 text-xs">
            {c.grade_scale.map((g) => (
              <span key={g.grade}>
                {g.grade}: {Number(g.min)}–{Number(g.max)}%
              </span>
            ))}
          </div>
        </div>

        <footer className="mt-14 grid grid-cols-3 text-center text-xs">
          <div className="mx-4 border-t border-black pt-1">
            Class Teacher{c.class_teacher ? ` (${c.class_teacher})` : ''}
          </div>
          <div className="mx-4 border-t border-black pt-1">Parent / Guardian</div>
          <div className="mx-4 border-t border-black pt-1">Principal</div>
        </footer>
        {c.published_at && (
          <p className="mt-6 text-center text-micro text-neutral-500">Published {formatDate(c.published_at)}</p>
        )}
      </Sheet>
    </PrintFrame>
  )
}
