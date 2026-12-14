"""Runs the discrepancy rules over one term and stores what they find.

Findings persist across runs, keyed by a fingerprint:

* still detected and open        -> kept open, refreshed
* still detected, but dismissed  -> left dismissed (a person decided)
* detected again after being auto-resolved -> reopened
* open but no longer detected    -> auto-resolved, because the data was fixed
"""

from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.db.models import Sum
from django.utils import timezone

from apps.academics.models import TeacherAssignment
from apps.core.settings_registry import load_settings
from apps.exams.models import DailyAttendance, Exam, ExamAttendance, MarkEntry
from apps.fees.models import ExamEligibility
from apps.schools.models import Enrolment, Section

from . import rules
from .models import Discrepancy, Severity, ValidationRun

AUTO_RESOLVED_NOTE = "Auto-resolved: no longer detected when validation was re-run."


class ValidationContext:
    """Everything the rules need for one term, loaded in a fixed number of queries."""

    def __init__(self, school, term):
        self.school = school
        self.term = term
        self.year = term.exam_scheme.academic_year
        self.settings = load_settings(school)
        self.attendance_on = self.settings["feature.attendance"]

        self.exams = {
            e.id: e
            for e in Exam.objects.filter(
                school=school, academic_year=self.year, component__term=term
            ).select_related("subject", "section__class_level", "component")
        }
        exam_ids = list(self.exams)

        self.enrolments = {
            e.id: e
            for e in Enrolment.objects.filter(
                school=school, academic_year=self.year
            ).select_related("student", "section__class_level")
        }

        self.attendance = (
            {
                (a.exam_id, a.enrolment_id): a
                for a in ExamAttendance.objects.filter(school=school, exam_id__in=exam_ids)
            }
            if self.attendance_on
            else {}
        )
        self.marks = {
            (m.exam_id, m.enrolment_id): m
            for m in MarkEntry.objects.filter(school=school, exam_id__in=exam_ids)
        }

        self.attendance_by_exam = defaultdict(list)
        for (exam_id, _), att in self.attendance.items():
            self.attendance_by_exam[exam_id].append(att)
        self.marks_by_exam = defaultdict(list)
        for (exam_id, _), mark in self.marks.items():
            self.marks_by_exam[exam_id].append(mark)

        self.eligibility = {
            d.enrolment_id: d
            for d in ExamEligibility.objects.filter(school=school, term=term)
        }

        self.teacher_for = {
            (a.section_id, a.subject_id): a.teacher_id
            for a in TeacherAssignment.objects.filter(school=school, academic_year=self.year)
        }
        self.class_teacher_for = dict(
            Section.objects.filter(school=school).values_list("id", "class_teacher_id")
        )

        self.daily_attendance = {
            row["enrolment_id"]: (row["present"] or 0, row["working"] or 0)
            for row in DailyAttendance.objects.filter(
                school=school, enrolment__academic_year=self.year
            )
            .values("enrolment_id")
            .annotate(present=Sum("days_present"), working=Sum("working_days"))
        }

        self._rosters = defaultdict(list)
        for enrolment in sorted(self.enrolments.values(), key=lambda e: e.roll_number):
            if enrolment.status == Enrolment.Status.ACTIVE:
                self._rosters[enrolment.section_id].append(enrolment)

        self._main_component_ids = self._main_components()
        self.main_percent_by_student = self._main_percentages()
        self._marks_by_roll_cache = {}

    # --- helpers used by rules ------------------------------------------------

    def _main_components(self):
        """The largest-weight component of each term, e.g. the half-yearly paper."""
        best = {}
        for exam in self.exams.values():
            component = exam.component
            current = best.get(component.term_id)
            if current is None or component.max_marks > current.max_marks:
                best[component.term_id] = component
        return {c.id for c in best.values()}

    def _main_percentages(self):
        result = defaultdict(dict)
        for (exam_id, enrolment_id), mark in self.marks.items():
            exam = self.exams[exam_id]
            if exam.component_id not in self._main_component_ids:
                continue
            if mark.is_absent or mark.marks_obtained is None:
                continue
            maximum = exam.component.max_marks
            if not (0 <= mark.marks_obtained <= maximum):
                continue  # already reported by R05; would distort averages
            if self.enrolment_section(enrolment_id) != exam.section_id:
                continue
            result[enrolment_id][exam_id] = mark.marks_obtained / maximum * Decimal(100)
        return result

    def roster(self, section_id):
        """Active enrolments of a section, by roll number."""
        return self._rosters.get(section_id, [])

    def marks_by_roll(self, exam_id):
        if exam_id not in self._marks_by_roll_cache:
            section_id = self.exams[exam_id].section_id
            values = {}
            for mark in self.marks_by_exam.get(exam_id, []):
                enrolment = self.enrolments.get(mark.enrolment_id)
                if enrolment is None or enrolment.section_id != section_id:
                    continue
                if mark.is_absent or mark.marks_obtained is None:
                    continue
                values[enrolment.roll_number] = mark.marks_obtained
            self._marks_by_roll_cache[exam_id] = values
        return self._marks_by_roll_cache[exam_id]

    def enrolment_section(self, enrolment_id):
        enrolment = self.enrolments.get(enrolment_id)
        if enrolment is None or enrolment.status != Enrolment.Status.ACTIVE:
            return None
        return enrolment.section_id

    def student_label(self, enrolment_id):
        enrolment = self.enrolments.get(enrolment_id)
        if enrolment is None:
            return f"Enrolment #{enrolment_id}"
        return (
            f"{enrolment.student.full_name} ({enrolment.section}, "
            f"Roll {enrolment.roll_number})"
        )

    @staticmethod
    def exam_label(exam):
        return f"{exam.subject.name} {exam.component.name} ({exam.section})"

    def finding(
        self,
        code,
        message,
        *,
        exam=None,
        enrolment_id=None,
        mark=None,
        section_id=None,
        teacher_id=None,
        key=None,
        details=None,
        severity=None,
    ):
        info = rules.REGISTRY[code]
        if exam is not None:
            section_id = exam.section_id
            if teacher_id is None:
                teacher_id = self.teacher_for.get((exam.section_id, exam.subject_id))
        elif section_id is None and enrolment_id is not None:
            enrolment = self.enrolments.get(enrolment_id)
            section_id = enrolment.section_id if enrolment else None

        if key is None:
            key = f"{exam.id if exam else '-'}:{enrolment_id or '-'}"
        return rules.Finding(
            rule_code=code,
            severity=severity or info.severity,
            message=message[:300],
            fingerprint=f"T{self.term.id}:{code}:{key}",
            exam_id=exam.id if exam else None,
            enrolment_id=enrolment_id,
            mark_entry_id=mark.id if mark else None,
            section_id=section_id,
            responsible_teacher_id=teacher_id,
            details=details or {},
        )


def collect_findings(ctx):
    findings = {}
    for info in rules.enabled_rules(ctx.settings):
        for finding in info.func(ctx):
            findings.setdefault(finding.fingerprint, finding)
    return findings


@transaction.atomic
def run_validation(school, term, user=None):
    ctx = ValidationContext(school, term)
    run = ValidationRun.objects.create(
        school=school,
        academic_year=ctx.year,
        scope=ValidationRun.Scope.TERM,
        term=term,
        triggered_by=user,
    )
    findings = collect_findings(ctx)

    existing = {
        d.fingerprint: d
        for d in Discrepancy.objects.select_for_update().filter(school=school, term=term)
    }
    now = timezone.now()
    to_create, to_update = [], []

    for fingerprint, f in findings.items():
        current = existing.get(fingerprint)
        if current is None:
            to_create.append(
                Discrepancy(
                    school=school,
                    validation_run=run,
                    term=term,
                    section_id=f.section_id,
                    fingerprint=fingerprint,
                    rule_code=f.rule_code,
                    severity=f.severity,
                    message=f.message,
                    details=f.details,
                    enrolment_id=f.enrolment_id,
                    exam_id=f.exam_id,
                    mark_entry_id=f.mark_entry_id,
                    responsible_teacher_id=f.responsible_teacher_id,
                )
            )
            continue

        current.validation_run = run
        current.severity = f.severity
        current.message = f.message
        current.details = f.details
        current.mark_entry_id = f.mark_entry_id
        current.responsible_teacher_id = f.responsible_teacher_id
        if current.status == Discrepancy.Status.RESOLVED:
            # It was fixed (or marked fixed) and has come back.
            current.status = Discrepancy.Status.OPEN
            current.resolved_by = None
            current.resolved_at = None
            current.resolution_note = ""
        to_update.append(current)

    for fingerprint, current in existing.items():
        if fingerprint not in findings and current.status == Discrepancy.Status.OPEN:
            current.status = Discrepancy.Status.RESOLVED
            current.resolution_note = AUTO_RESOLVED_NOTE
            current.resolved_at = now
            current.resolved_by = None
            to_update.append(current)

    Discrepancy.objects.bulk_create(to_create, batch_size=500)
    Discrepancy.objects.bulk_update(
        to_update,
        [
            "validation_run",
            "severity",
            "message",
            "details",
            "mark_entry",
            "responsible_teacher",
            "status",
            "resolved_by",
            "resolved_at",
            "resolution_note",
        ],
        batch_size=500,
    )

    counts = defaultdict(int)
    for f in findings.values():
        counts[f.severity] += 1
    run.rules_executed = len(rules.enabled_rules(ctx.settings))
    run.records_checked = len(ctx.marks) + len(ctx.attendance)
    run.blocker_count = counts[Severity.BLOCKER]
    run.warning_count = counts[Severity.WARNING]
    run.info_count = counts[Severity.INFO]
    run.finished_at = timezone.now()
    run.save()
    return run


def open_blocker_count(school, term, semester=None, section=None):
    blockers = Discrepancy.objects.filter(
        school=school,
        term=term,
        status=Discrepancy.Status.OPEN,
        severity=Severity.BLOCKER,
    )
    if semester:
        # A finding tied to no section concerns every semester.
        blockers = blockers.filter(Q(section__isnull=True) | Q(section__class_level__number=semester))
    if section:
        blockers = blockers.filter(Q(section__isnull=True) | Q(section=section))
    return blockers.count()
