"""Builds a demo college from .xlsx workbooks.

    python manage.py seed_demo --reset
    python manage.py seed_demo --reset --data-dir path/to/workbooks

Nothing about the college is in this file: its details, departments, subjects,
people, marks, fees and queries all come from the workbooks (by default those in
``backend/fixtures/demo_data``; see apps/core/demo_data.py for the columns).

The sample marks carry a known list of errors for the discrepancy rules, listed
in the ``planted_errors`` sheet. They are saved with the same fingerprints the
engine uses, so the validation screen can show "planted N, found N".

With DEMO_MODE every login uses DEMO_PASSWORD; otherwise each has its own
password, written once to demo_credentials.csv.
"""

import csv
import json
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.academics.models import (
    AssessmentComponent,
    ExamScheme,
    GradeBand,
    GradeScale,
    Subject,
    TeacherAssignment,
    Term,
)
from apps.accounts.constants import Role
from apps.accounts.models import User
from apps.accounts.passwords import random_password
from apps.core import demo_data, demo_portal
from apps.core.demo_data import DemoDataError
from apps.core.models import SchoolSetting
from apps.core.settings_registry import InvalidSetting, term_label, validate
from apps.exams.models import Exam, MarkEntry
from apps.reports.models import TermResult
from apps.reports.services.compute import compute_results
from apps.schools.models import (
    AcademicYear,
    ClassLevel,
    Department,
    Enrolment,
    School,
    Section,
    Student,
    Teacher,
)

DEFAULT_DATA_DIR = settings.BASE_DIR / "fixtures" / "demo_data"
SCHOOL_FIELDS = ("name", "code", "board", "address", "city", "state", "contact_email", "contact_phone")
POLICY_FIELDS = ("fee_gate_from_class", "no_detention_up_to_class")


class Command(BaseCommand):
    help = "Create a demo college from .xlsx workbooks."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the existing demo college first.")
        parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="Folder holding the workbooks.")
        parser.add_argument(
            "--per-section", type=int,
            help="Load only roll numbers up to this one in each section (a smaller, faster demo).",
        )

    def handle(self, *args, reset, data_dir, per_section, **options):
        try:
            data = demo_data.load(data_dir)
            college = {row.text("field"): row.text("value", required=False) for row in data["college"]}
            missing = [f for f in ("code", "name") if not college.get(f)]
            if missing:
                raise DemoDataError(f"college.xlsx, sheet 'college': set {' and '.join(missing)}.")
            existing = School.objects.filter(code=college["code"]).first()
            if existing and not reset:
                raise CommandError(f"College '{college['code']}' already exists. Re-run with --reset to rebuild it.")
            # One transaction: a bad row leaves the database as it was.
            with transaction.atomic():
                if existing:
                    self.delete_college(existing)
                    self.stdout.write("Deleted the previous demo college.")
                self.build(data, college, per_section)
        except (DemoDataError, InvalidSetting) as exc:
            raise CommandError(str(exc)) from exc
        except (IntegrityError, ValidationError) as exc:
            raise CommandError(f"The workbooks contain conflicting rows: {exc}") from exc
        self.report()

    @staticmethod
    def delete_college(school):
        # Departments are protected by the rows that point at them, so clear
        # those links before the cascade from School starts.
        Student.objects.filter(school=school).update(department=None)
        Subject.objects.filter(school=school).update(department=None)
        Teacher.objects.filter(school=school).delete()
        school.delete()

    # ------------------------------------------------------------------ build

    def build(self, data, college, per_section):
        self.school = school = School.objects.create(
            **{f: college.get(f, "") for f in SCHOOL_FIELDS}, fee_gate_enabled=False,
            # Optional rules; left out, the model's defaults apply.
            **{f: int(college[f]) for f in POLICY_FIELDS if college.get(f)},
        )
        for row in data["settings"]:
            key = row.text("key")
            try:
                value = json.loads(row.text("value"))
            except ValueError:
                row.fail("'value' must be JSON, e.g. true, 33 or \"text\"")
            SchoolSetting.objects.create(school=school, key=key, value=validate(key, value))

        self.password_hash = make_password(settings.DEMO_PASSWORD) if settings.DEMO_MODE else None
        self.credentials = []
        self.build_structure(data, college)
        self.build_people(data, per_section)
        self.build_marks(data)
        self.compute(data)
        self.write_manifest(data)
        demo_portal.add(self, data)

    def build_structure(self, data, college):
        """Sessions, grading, departments, subjects and sections."""
        school = self.school
        scale = GradeScale.objects.create(
            school=school, name=college.get("scale_name") or "Grade scale", is_default=True
        )
        GradeBand.objects.bulk_create([
            GradeBand(
                school=school, grade_scale=scale, grade=row.text("grade"), min_percent=row.number("min_percent"),
                max_percent=row.number("max_percent"), is_pass=row.flag("passes"),
                grade_point=row.number("grade_point", required=False),
            )
            for row in data["grade_scale"]
        ])

        section_levels = defaultdict(set)  # session -> semester numbers
        for row in data["sections"]:
            section_levels[row.text("session")].add(row.whole("semester"))
        label = term_label(school)
        self.levels = {
            n: ClassLevel.objects.create(school=school, number=n, name=f"{label} {n}")
            for n in sorted({n for numbers in section_levels.values() for n in numbers})
        }

        self.years, self.terms, self.published = {}, {}, {}
        for row in data["sessions"]:
            name = row.text("session")
            year = AcademicYear.objects.create(
                school=school, name=name, start_date=row.day("starts_on"), end_date=row.day("ends_on"),
                is_current=row.flag("current"),
            )
            scheme = ExamScheme.objects.create(
                school=school, name=row.text("scheme"), academic_year=year, grade_scale=scale,
                passing_percent=row.number("passing_percent"),
            )
            scheme.class_levels.set([self.levels[n] for n in section_levels[name]])
            self.years[name] = year
            self.terms[name] = Term.objects.create(
                school=school, exam_scheme=scheme, name=row.text("term"), sequence=1, weight_percent=100,
                starts_on=row.day("term_starts"), ends_on=row.day("term_ends"),
            )
            days = row.whole("published_days_ago", required=False)
            if days is not None:
                self.published[name] = days
        if not any(year.is_current for year in self.years.values()):
            raise DemoDataError("college.xlsx, sheet 'sessions': one session must be current.")

        self.components = {}
        for row in data["papers"]:
            session, code = row.text("session"), row.text("code")
            part = row.text("part")
            if part not in AssessmentComponent.Part.values:
                row.fail(f"'part' must be one of {', '.join(AssessmentComponent.Part.values)}")
            term = row.lookup(self.terms, session, "session")
            self.components[(session, code)] = AssessmentComponent.objects.create(
                school=school, term=term, name=row.text("name"), code=code, part=part,
                max_marks=row.number("max_marks"), sequence=len(self.components) + 1,
            )

        self.departments = {
            row.text("code"): Department.objects.create(school=school, code=row.text("code"), name=row.text("name"))
            for row in data["departments"]
        }
        self.subjects = {}  # (semester, code) -> Subject
        for row in data["subjects"]:
            semester, code = row.whole("semester"), row.text("code")
            kind = row.text("course_type")
            if kind not in Subject.CourseType.values:
                row.fail(f"'course_type' must be one of {', '.join(Subject.CourseType.values)}")
            self.subjects[(semester, code)] = Subject.objects.create(
                school=school, class_level=row.lookup(self.levels, semester, "semester"),
                department=row.lookup(self.departments, row.text("department"), "department"),
                name=row.text("name"), code=code, credits=row.number("credits"), course_type=kind,
                display_order=row.whole("order"),
            )
        self.sections = {}  # (session, name, semester) -> Section
        by_name = {}
        for row in data["sections"]:
            session, name, semester = row.text("session"), row.text("name"), row.whole("semester")
            row.lookup(self.years, session, "session")
            row.lookup(self.departments, row.text("department"), "department")
            if (name, semester) not in by_name:
                by_name[(name, semester)] = Section.objects.create(
                    school=school, class_level=self.levels[semester], name=name
                )
            self.sections[(session, name, semester)] = by_name[(name, semester)]

    def user(self, username, role, first, last):
        password_hash = self.password_hash
        if password_hash is None:
            password = random_password()
            password_hash = make_password(password)
            self.credentials.append((username, password))
        return User.objects.create(
            username=username, password=password_hash, school=self.school, role=role,
            first_name=first, last_name=last,
        )

    def build_people(self, data, per_section):
        school = self.school
        self.staff_logins = []
        self.office = None
        for row in data["staff"]:
            role = row.text("role")
            if role not in Role.values:
                row.fail(f"'role' must be one of {', '.join(Role.values)}")
            user = self.user(row.text("username"), role, row.text("first_name"), row.text("last_name", False))
            self.office = self.office or user
            self.staff_logins.append(user.username)
        if self.office is None:
            raise DemoDataError("teachers.xlsx, sheet 'staff': add at least one office user.")

        self.teachers, self.exam_cell = {}, None
        for row in data["teachers"]:
            user = self.user(row.text("username"), Role.TEACHER, row.text("first_name"), row.text("last_name", False))
            teacher = Teacher.objects.create(
                school=school, user=user,
                department=row.lookup(self.departments, row.text("department"), "department"),
                employee_no=row.text("employee_no"), is_exam_cell=row.flag("exam_cell"),
            )
            self.teachers[user.username] = user
            if teacher.is_exam_cell:
                self.exam_cell = self.exam_cell or teacher

        rolls = defaultdict(int)  # admission number -> highest roll in any session
        for row in data["enrolments"]:
            number = row.text("admission_number")
            rolls[number] = max(rolls[number], row.whole("roll_number"))
        self.left_out = {n for n, roll in rolls.items() if per_section and roll > per_section}

        self.students, self.by_username = {}, {}
        for row in data["students"]:
            number = row.text("admission_number")
            if number in self.left_out:
                continue
            username = row.text("username")
            first, last = row.text("first_name"), row.text("last_name", False)
            student = Student.objects.create(
                school=school, admission_number=number, enrollment_no=row.text("enrollment_no", False),
                first_name=first, last_name=last, user=self.user(username, Role.STUDENT, first, last),
                department=row.lookup(self.departments, row.text("department"), "department"),
                semester=row.whole("semester"),
            )
            self.students[number] = self.by_username[username] = student

        self.enrolments = {}  # (session, admission number) -> Enrolment
        for row in data["enrolments"]:
            number, session = row.text("admission_number"), row.text("session")
            if number in self.left_out:
                continue
            year = row.lookup(self.years, session, "session")
            self.enrolments[(session, number)] = Enrolment(
                school=school, student=row.lookup(self.students, number, "admission number"),
                academic_year=year, roll_number=row.whole("roll_number"), enrolled_on=row.day("enrolled_on"),
                section=row.lookup(
                    self.sections, (session, row.text("section"), row.whole("semester")), "section"
                ),
            )
        Enrolment.objects.bulk_create(self.enrolments.values(), batch_size=500)

        self.teacher_of_paper = {}
        for row in data["assignments"]:
            session, semester = row.text("session"), row.whole("semester")
            section = row.lookup(self.sections, (session, row.text("section"), semester), "section")
            subject = row.lookup(self.subjects, (semester, row.text("subject_code")), "subject")
            teacher = row.lookup(self.teachers, row.text("username"), "teacher")
            TeacherAssignment.objects.create(
                school=school, academic_year=self.years[session], teacher=teacher, section=section,
                subject=subject,
            )
            self.teacher_of_paper[(section.pk, subject.pk)] = teacher

    def exam_key(self, row):
        return (row.text("session"), row.text("section"), row.whole("semester"),
                row.text("subject_code"), row.text("paper_code"))

    def build_marks(self, data):
        school = self.school
        self.exams = {}
        for row in data["exams"]:
            session, section, semester, subject, paper = key = self.exam_key(row)
            status = row.text("status")
            if status not in Exam.Status.values:
                row.fail(f"'status' must be one of {', '.join(Exam.Status.values)}")
            self.exams[key] = Exam(
                school=school, academic_year=row.lookup(self.years, session, "session"),
                component=row.lookup(self.components, (session, paper), "paper"),
                section=row.lookup(self.sections, (session, section, semester), "section"),
                subject=row.lookup(self.subjects, (semester, subject), "subject"),
                held_on=row.day("held_on"), status=status,
            )
        Exam.objects.bulk_create(self.exams.values(), batch_size=500)

        entries = []
        for row in data["marks"]:
            key, number = self.exam_key(row), row.text("admission_number")
            if number in self.left_out:
                continue
            exam = row.lookup(self.exams, key, "exam")
            absent = row.text("marks").upper() == "AB"
            entries.append(
                MarkEntry(
                    school=school, exam=exam,
                    enrolment=row.lookup(self.enrolments, (key[0], number), "enrolment"),
                    marks_obtained=None if absent else row.number("marks"), is_absent=absent,
                    uploaded_by=self.teacher_of_paper.get((exam.section_id, exam.subject_id), self.office),
                )
            )
        MarkEntry.objects.bulk_create(entries, batch_size=1000)
        self.mark_count = len(entries)

    def compute(self, data):
        # Oldest first: a later result builds its CGPA and attempts on the earlier ones.
        for name in sorted(self.terms, key=lambda n: self.years[n].start_date):
            compute_results(self.terms[name].pk)
            if name in self.published:
                TermResult.objects.filter(school=self.school, term=self.terms[name]).update(
                    status=TermResult.Status.PUBLISHED,
                    published_at=timezone.now() - timedelta(days=self.published[name]),
                    published_by=self.office,
                )

    def write_manifest(self, data):
        """One list of planted errors per term, keyed the way the engine keys them."""
        planted = defaultdict(list)
        for row in data["planted_errors"]:
            rule, key = row.text("rule"), self.exam_key(row)
            exam = row.lookup(self.exams, key, "exam")
            number, other = row.text("admission_number", False), row.text("other_section", False)
            if other:
                pair = row.lookup(self.exams, (key[0], other, *key[2:]), "exam")
                low, high = sorted((exam.pk, pair.pk))
                fingerprint = f"{low}:{rule}:{high}"
            elif number:
                if number in self.left_out:
                    row.fail("this planted error is on a student that --per-section left out")
                fingerprint = f"{exam.pk}:{rule}:{row.lookup(self.enrolments, (key[0], number), 'enrolment').pk}"
            else:
                fingerprint = f"{exam.pk}:{rule}:-"
            first, _, second = fingerprint.split(":")
            term = self.terms[key[0]]
            planted[term.pk].append(
                {"rule": rule, "fingerprint": f"T{term.pk}:{rule}:{first}:{second}",
                 "description": row.text("description", False)}
            )
        self.planted = [item for items in planted.values() for item in items]

        directory = settings.MEDIA_ROOT / "demo"
        directory.mkdir(parents=True, exist_ok=True)
        for stale in directory.glob(f"planted-{self.school.code}-term*.json"):
            stale.unlink()  # left by a previous seed whose terms no longer exist
        self.manifests = []
        for term_id, items in planted.items():
            path = directory / f"planted-{self.school.code}-term{term_id}.json"
            path.write_text(json.dumps(items, indent=2), encoding="utf-8")
            self.manifests.append(path)

    # --------------------------------------------------------------- report

    def report(self):
        by_rule = defaultdict(int)
        for p in self.planted:
            by_rule[p["rule"]] += 1
        self.stdout.write(self.style.SUCCESS(
            f"\nCreated {self.school.name} at {timezone.localtime():%H:%M}: {len(self.departments)} departments, "
            f"{len(self.students)} students, {len(self.exams)} papers, {self.mark_count} marks."
        ))
        if self.planted:
            self.stdout.write(f"Planted {len(self.planted)} errors: "
                              + ", ".join(f"{k} x{v}" for k, v in sorted(by_rule.items())))
            for path in self.manifests:
                self.stdout.write(f"Manifest: {path}")
        if settings.DEMO_MODE:
            self.stdout.write(f"\nLogins (DEMO_MODE, password for all: {settings.DEMO_PASSWORD})")
        else:
            path = settings.DEMO_CREDENTIALS_PATH
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["username", "password"])
                writer.writerows(self.credentials)
            self.stdout.write(f"\nRandom passwords written once to {path}")
        self.stdout.write(f"  Teachers ({len(self.teachers)}): " + ", ".join(self.teachers))
        usernames = sorted(self.by_username)
        if usernames:
            self.stdout.write(f"  Students ({len(usernames)}): {usernames[0]} ... {usernames[-1]}")
        self.stdout.write("  Office: " + ", ".join(self.staff_logins))
        self.stdout.write("  Django admin: create your own account with  python manage.py createsuperuser")
