"""The discrepancy rules.

Each rule is a plain function that receives a :class:`ValidationContext` (all
of one term's data, loaded up front) and yields :class:`Finding` objects.
Registering a rule is one decorator, so adding a check never touches the
engine:

    @rule("R99", Severity.WARNING, "Short title")
    def my_rule(ctx):
        ...
        yield ctx.finding(...)

Rules never modify data. They only report; a person decides what to do.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from apps.exams.models import ExamAttendance

from .models import Severity

Presence = ExamAttendance.Presence


@dataclass(frozen=True)
class RuleInfo:
    code: str
    severity: str
    title: str
    category: str
    func: object


@dataclass
class Finding:
    rule_code: str
    severity: str
    message: str
    fingerprint: str
    exam_id: int | None = None
    enrolment_id: int | None = None
    mark_entry_id: int | None = None
    section_id: int | None = None
    responsible_teacher_id: int | None = None
    details: dict = field(default_factory=dict)


REGISTRY: dict[str, RuleInfo] = {}


def rule(code, severity, title, category):
    def register(func):
        if code in REGISTRY:
            raise ValueError(f"Duplicate rule code {code}")
        REGISTRY[code] = RuleInfo(code, severity, title, category, func)
        return func

    return register


def _num(value):
    return str(value) if value is not None else None


# --- Completeness ---------------------------------------------------------


#: Rules that only mean something while a feature is switched on.
ATTENDANCE_RULES = ("R03", "R07", "R08", "R10", "R16")
FEE_RULES = ("R09",)


def enabled_rules(config):
    """The rules that run for these settings, in registry order. A disabled
    rule is neither executed nor listed."""
    wanted = set(config["rules.enabled"])
    for feature, codes in (("feature.attendance", ATTENDANCE_RULES), ("feature.fees", FEE_RULES)):
        if config[feature]:
            wanted |= set(codes)
        else:
            wanted -= set(codes)
    return [info for code, info in REGISTRY.items() if code in wanted]


@rule("R01", Severity.BLOCKER, "Exam not uploaded", "Completeness")
def exam_not_uploaded(ctx):
    for exam in ctx.exams.values():
        if not ctx.attendance_by_exam.get(exam.id) and not ctx.marks_by_exam.get(exam.id):
            yield ctx.finding(
                "R01",
                (
                    f"No attendance or marks uploaded for {ctx.exam_label(exam)}."
                    if ctx.attendance_on
                    else f"No marks entered for {ctx.exam_label(exam)}."
                ),
                exam=exam,
            )


@rule("R02", Severity.INFO, "Student with no mark", "Completeness")
def present_without_marks(ctx):
    """Without attendance, a missing mark is a valid state worth knowing about.
    With it, a student who sat the paper and has no mark blocks publication."""
    if not ctx.attendance_on:
        for exam in ctx.exams.values():
            if not ctx.marks_by_exam.get(exam.id):
                continue  # the whole paper is missing: R01
            for enrolment in ctx.roster(exam.section_id):
                if (exam.id, enrolment.id) not in ctx.marks:
                    yield ctx.finding(
                        "R02",
                        f"{ctx.student_label(enrolment.id)} has no mark in "
                        f"{ctx.exam_label(exam)}.",
                        exam=exam,
                        enrolment_id=enrolment.id,
                    )
        return
    for (exam_id, enrolment_id), att in ctx.attendance.items():
        if att.presence == Presence.PRESENT and (exam_id, enrolment_id) not in ctx.marks:
            exam = ctx.exams[exam_id]
            yield ctx.finding(
                "R02",
                f"{ctx.student_label(enrolment_id)} sat {ctx.exam_label(exam)} "
                f"but has no marks.",
                exam=exam,
                enrolment_id=enrolment_id,
                severity=Severity.BLOCKER,
            )


@rule("R03", Severity.BLOCKER, "Marks without attendance record", "Completeness")
def marks_without_attendance(ctx):
    for (exam_id, enrolment_id), mark in ctx.marks.items():
        exam = ctx.exams[exam_id]
        if ctx.enrolment_section(enrolment_id) != exam.section_id:
            continue  # reported by R04 instead
        if (exam_id, enrolment_id) not in ctx.attendance:
            yield ctx.finding(
                "R03",
                f"{ctx.student_label(enrolment_id)} has marks in {ctx.exam_label(exam)} "
                f"but no exam attendance record.",
                exam=exam,
                enrolment_id=enrolment_id,
                mark=mark,
            )


@rule("R04", Severity.BLOCKER, "Student not in this section", "Completeness")
def marks_for_student_outside_section(ctx):
    for (exam_id, enrolment_id), mark in ctx.marks.items():
        exam = ctx.exams[exam_id]
        if ctx.enrolment_section(enrolment_id) != exam.section_id:
            enrolment = ctx.enrolments.get(enrolment_id)
            if enrolment is None:
                where = "no enrolment this year"
            elif enrolment.status != enrolment.Status.ACTIVE:
                where = f"{enrolment.section}, status {enrolment.get_status_display()}"
            else:
                where = str(enrolment.section)
            yield ctx.finding(
                "R04",
                f"Marks in {ctx.exam_label(exam)} belong to "
                f"{ctx.student_label(enrolment_id)}, who is in {where}.",
                exam=exam,
                enrolment_id=enrolment_id,
                mark=mark,
            )


# --- Validity -------------------------------------------------------------


@rule("R05", Severity.BLOCKER, "Marks out of range", "Validity")
def marks_out_of_range(ctx):
    for (exam_id, enrolment_id), mark in ctx.marks.items():
        if mark.is_absent or mark.marks_obtained is None:
            continue
        exam = ctx.exams[exam_id]
        maximum = exam.component.max_marks
        if mark.marks_obtained < 0 or mark.marks_obtained > maximum:
            yield ctx.finding(
                "R05",
                f"{ctx.student_label(enrolment_id)} has {mark.marks_obtained} in "
                f"{ctx.exam_label(exam)}; allowed range is 0-{maximum}.",
                exam=exam,
                enrolment_id=enrolment_id,
                mark=mark,
                details={"marks": _num(mark.marks_obtained), "max": _num(maximum)},
            )


# --- Cross-reference ------------------------------------------------------


@rule("R07", Severity.BLOCKER, "Absent but has marks", "Cross-reference")
def absent_with_marks(ctx):
    for (exam_id, enrolment_id), att in ctx.attendance.items():
        if att.presence == Presence.PRESENT:
            continue
        mark = ctx.marks.get((exam_id, enrolment_id))
        if mark and not mark.is_absent and mark.marks_obtained is not None:
            exam = ctx.exams[exam_id]
            yield ctx.finding(
                "R07",
                f"{ctx.student_label(enrolment_id)} is recorded "
                f"{att.get_presence_display().lower()} for {ctx.exam_label(exam)} "
                f"but has {mark.marks_obtained} marks.",
                exam=exam,
                enrolment_id=enrolment_id,
                mark=mark,
                details={"presence": att.presence, "marks": _num(mark.marks_obtained)},
            )


@rule("R08", Severity.BLOCKER, "Present but marked AB", "Cross-reference")
def present_but_marked_absent(ctx):
    for (exam_id, enrolment_id), att in ctx.attendance.items():
        mark = ctx.marks.get((exam_id, enrolment_id))
        if att.presence == Presence.PRESENT and mark and mark.is_absent:
            exam = ctx.exams[exam_id]
            yield ctx.finding(
                "R08",
                f"{ctx.student_label(enrolment_id)} sat {ctx.exam_label(exam)} "
                f"but the marks sheet says AB.",
                exam=exam,
                enrolment_id=enrolment_id,
                mark=mark,
            )


@rule("R09", Severity.BLOCKER, "Not eligible but sat exam", "Cross-reference")
def ineligible_student_sat_exam(ctx):
    # One pass over the records: which papers did each student sit?
    papers = defaultdict(set)
    for (exam_id, enrolment_id), att in ctx.attendance.items():
        if att.presence == Presence.PRESENT:
            papers[enrolment_id].add(exam_id)
    for (exam_id, enrolment_id), mark in ctx.marks.items():
        if not mark.is_absent:
            papers[enrolment_id].add(exam_id)

    for enrolment_id, decision in ctx.eligibility.items():
        if decision.may_sit_exam or not papers.get(enrolment_id):
            continue
        yield ctx.finding(
            "R09",
            f"{ctx.student_label(enrolment_id)} was blocked for unpaid fees "
            f"(Rs. {decision.outstanding_amount} outstanding) but sat "
            f"{len(papers[enrolment_id])} paper(s) without a principal override.",
            enrolment_id=enrolment_id,
            details={"outstanding": _num(decision.outstanding_amount)},
        )

@rule("R10", Severity.WARNING, "Attendance below minimum", "Cross-reference")
def low_attendance(ctx):
    minimum = ctx.school.minimum_attendance_percent
    for enrolment_id, (present, working) in ctx.daily_attendance.items():
        if not working:
            continue
        percent = (Decimal(present) / Decimal(working) * 100).quantize(Decimal("0.1"))
        if percent < minimum:
            enrolment = ctx.enrolments[enrolment_id]
            yield ctx.finding(
                "R10",
                f"{ctx.student_label(enrolment_id)} attended {present} of {working} "
                f"days ({percent}%), below the college minimum of {minimum}%.",
                enrolment_id=enrolment_id,
                section_id=enrolment.section_id,
                teacher_id=ctx.class_teacher_for.get(enrolment.section_id),
                details={"percent": str(percent), "present": present, "working": working},
            )


@rule("R12", Severity.WARNING, "Zero marks", "Cross-reference")
def zero_marks_while_present(ctx):
    for (exam_id, enrolment_id), mark in ctx.marks.items():
        att = ctx.attendance.get((exam_id, enrolment_id))
        present = att and att.presence == Presence.PRESENT
        if (present or not ctx.attendance_on) and not mark.is_absent and mark.marks_obtained == 0:
            exam = ctx.exams[exam_id]
            question = (
                "while present. Genuine zero, or should this be AB?"
                if ctx.attendance_on
                else "Genuine zero, or a mark not yet entered?"
            )
            yield ctx.finding(
                "R12",
                f"{ctx.student_label(enrolment_id)} scored 0 in {ctx.exam_label(exam)}"
                f"{' ' if ctx.attendance_on else '. '}{question}",
                exam=exam,
                enrolment_id=enrolment_id,
                mark=mark,
            )


# --- Anomaly --------------------------------------------------------------

@rule("R13", Severity.WARNING, "One subject far below the rest", "Anomaly")
def subject_outlier(ctx):
    """A student strong everywhere but one subject: often a typo or a mark
    entered against the wrong roll number."""
    strong = Decimal(str(ctx.settings["rules.r13.high_avg"]))
    weak = Decimal(str(ctx.settings["rules.r13.low_score"]))
    for enrolment_id, by_exam in ctx.main_percent_by_student.items():
        if len(by_exam) < ctx.settings["rules.r13.min_subjects"]:
            continue
        for exam_id, percent in by_exam.items():
            others = [p for e, p in by_exam.items() if e != exam_id]
            average = sum(others) / len(others)
            if average >= strong and percent <= weak:
                exam = ctx.exams[exam_id]
                yield ctx.finding(
                    "R13",
                    f"{ctx.student_label(enrolment_id)} averages "
                    f"{average.quantize(Decimal('0.1'))}% in other subjects but "
                    f"{percent.quantize(Decimal('0.1'))}% in {ctx.exam_label(exam)}.",
                    exam=exam,
                    enrolment_id=enrolment_id,
                    mark=ctx.marks.get((exam_id, enrolment_id)),
                    details={
                        "this_percent": str(percent.quantize(Decimal("0.1"))),
                        "others_average": str(average.quantize(Decimal("0.1"))),
                    },
                )


@rule("R14", Severity.WARNING, "Marks identical to another section", "Anomaly")
def duplicated_column(ctx):
    """The same marks, roll by roll, in two sections: the classic copy-paste
    of the wrong column into a spreadsheet."""
    minimum = ctx.settings["rules.r14.min_students"]
    groups = defaultdict(list)
    for exam in ctx.exams.values():
        groups[(exam.subject_id, exam.component_id)].append(exam)

    for exams in groups.values():
        exams.sort(key=lambda e: e.id)
        for i, first in enumerate(exams):
            first_marks = ctx.marks_by_roll(first.id)
            for second in exams[i + 1 :]:
                second_marks = ctx.marks_by_roll(second.id)
                common = first_marks.keys() & second_marks.keys()
                if len(common) < minimum:
                    continue
                if all(first_marks[r] == second_marks[r] for r in common):
                    yield ctx.finding(
                        "R14",
                        f"{ctx.exam_label(second)} has exactly the same marks, roll by "
                        f"roll, as {first.section} ({len(common)} students). "
                        f"Was a column copied from the wrong sheet?",
                        exam=second,
                        key=f"{first.id}:{second.id}",
                        details={"other_exam": first.id, "students_compared": len(common)},
                    )


UNIFORM_MIN_STUDENTS = 5


@rule("R15", Severity.WARNING, "Every student has the same marks", "Anomaly")
def uniform_marks(ctx):
    for exam in ctx.exams.values():
        values = [
            m.marks_obtained
            for m in ctx.marks_by_exam.get(exam.id, [])
            if not m.is_absent and m.marks_obtained is not None
        ]
        if len(values) >= UNIFORM_MIN_STUDENTS and len(set(values)) == 1:
            yield ctx.finding(
                "R15",
                f"All {len(values)} students scored exactly {values[0]} in "
                f"{ctx.exam_label(exam)}. Was one value filled down the column?",
                exam=exam,
                details={"value": _num(values[0]), "students": len(values)},
            )


@rule("R16", Severity.INFO, "Absent from every exam", "Anomaly")
def absent_from_everything(ctx):
    by_student = defaultdict(list)
    for (exam_id, enrolment_id), att in ctx.attendance.items():
        by_student[enrolment_id].append(att.presence)
    for enrolment_id, presences in by_student.items():
        if len(presences) >= 2 and all(p == Presence.ABSENT for p in presences):
            enrolment = ctx.enrolments.get(enrolment_id)
            section_id = enrolment.section_id if enrolment else None
            yield ctx.finding(
                "R16",
                f"{ctx.student_label(enrolment_id)} was absent from all "
                f"{len(presences)} papers this term. Long leave, or has the student left?",
                enrolment_id=enrolment_id,
                section_id=section_id,
                teacher_id=ctx.class_teacher_for.get(section_id),
            )
