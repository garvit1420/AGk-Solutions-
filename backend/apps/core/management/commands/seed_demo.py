"""Builds the demo college with deliberately planted errors.

    python manage.py seed_demo --reset

Creates one college (school code ``sunrise``): three departments (CSE, ECE, ME),
semesters 3 and 5, 60 students per department per semester in two sections,
6 subjects per department, a midterm and an end-term paper per subject, 3
teachers per department, marks, and a known list of errors for every active
discrepancy rule. The list is saved with the same fingerprints the engine uses,
so the validation screen can show "planted N, found N".

Also an earlier published semester, fees, queries and an answer sheet for the
student portal (see apps/core/demo_portal.py).

With DEMO_MODE every login uses the password printed at the end; otherwise each
has its own, written once to demo_credentials.csv.
"""

import csv
import json
import random
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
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
from apps.accounts.passwords import random_password
from apps.accounts.models import User
from apps.core import demo_portal
from apps.core.models import SchoolSetting
from apps.exams.models import Exam, MarkEntry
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

CODE = "sunrise"
PASSWORD = "Sunrise@2026"

FIRST_NAMES = [
    "Aarav", "Vihaan", "Kabir", "Arjun", "Reyansh", "Ayaan", "Ishaan", "Dhruv", "Krish", "Rohan",
    "Yash", "Harsh", "Lakshya", "Parth", "Dev", "Aditya", "Kunal", "Manav", "Pranav", "Tanmay",
    "Diya", "Ananya", "Ishita", "Saanvi", "Aadhya", "Myra", "Kavya", "Riya", "Pari", "Anika",
    "Navya", "Tanvi", "Khushi", "Sneha", "Pooja", "Nidhi", "Mahi", "Jiya", "Avni", "Kriti",
]
SURNAMES = [
    "Sharma", "Rathore", "Choudhary", "Joshi", "Mehta", "Singh", "Bhati", "Purohit", "Vyas",
    "Agarwal", "Jain", "Gehlot", "Shekhawat", "Mathur", "Soni", "Bishnoi", "Parihar",
    "Bohra", "Kumawat", "Saini", "Meena", "Jangid", "Sankhla", "Tak",
]
TEACHER_NAMES = [
    "Ramesh Bhati", "Sunita Sharma", "Anil Joshi", "Kavita Rathore", "Mahesh Vyas",
    "Rekha Purohit", "Suresh Mathur", "Neelam Choudhary", "Deepak Gehlot",
]

SEMESTERS = (3, 5)
SECTION_LETTERS = ("A", "B")
DEPARTMENTS = {
    "CSE": ("Computer Science and Engineering", {
        3: ["Data Structures", "Digital Logic", "Discrete Mathematics"],
        5: ["Operating Systems", "Database Systems", "Computer Networks"],
    }),
    "ECE": ("Electronics and Communication Engineering", {
        3: ["Network Theory", "Electronic Devices", "Signals and Systems"],
        5: ["Analog Communication", "Microprocessors", "Control Systems"],
    }),
    "ME": ("Mechanical Engineering", {
        3: ["Engineering Mechanics", "Thermodynamics", "Material Science"],
        5: ["Heat Transfer", "Machine Design", "Fluid Machinery"],
    }),
}
#: (grade, lowest, highest, passes, grade point)
GRADES = [("A1", 91, 100, True, 10), ("A2", 81, 90, True, 9), ("B1", 71, 80, True, 8),
          ("B2", 61, 70, True, 7), ("C1", 51, 60, True, 6), ("C2", 41, 50, True, 5),
          ("D", 33, 40, True, 4), ("E", 0, 32, False, 0)]
#: (name, code, maximum, day of the first paper)
PAPERS = [("Midterm", "MID", 30, date(2026, 9, 14)), ("End Term", "END", 70, date(2026, 11, 23))]


class Command(BaseCommand):
    help = "Create the demo college with planted errors."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the existing demo college first.")
        parser.add_argument(
            "--per-section", type=int, default=30,
            help="Students per section; each department and semester has two sections.",
        )
        parser.add_argument("--seed", type=int, default=2026)

    def handle(self, *args, reset, per_section, seed, **options):
        if per_section < 12:
            raise CommandError("--per-section must be at least 12 so every rule can be planted.")
        existing = School.objects.filter(code=CODE).first()
        if existing and not reset:
            raise CommandError(f"School '{CODE}' already exists. Re-run with --reset to rebuild it.")
        self.rng = random.Random(seed)
        with transaction.atomic():
            if existing:
                self.delete_college(existing)
                self.stdout.write("Deleted the previous demo college.")
            self.build(per_section)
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

    def build(self, per_section):
        rng = self.rng
        self.school = school = School.objects.create(
            name="Sunrise Public School",
            code=CODE,
            board="other",
            address="Residency Road, Sardarpura",
            city="Jodhpur",
            state="Rajasthan",
            contact_email="office@sunrise.example.com",
            contact_phone="9829012345",
            fee_gate_enabled=False,
        )
        year = AcademicYear.objects.create(
            school=school, name="2026-27", start_date=date(2026, 7, 1), end_date=date(2027, 6, 30),
            is_current=True,
        )
        self.password_hash = make_password(PASSWORD) if settings.DEMO_MODE else None
        self.credentials = []
        self.principal = self.user(f"{CODE}.principal", Role.PRINCIPAL, "Meera", "Vyas")

        levels = {
            n: ClassLevel.objects.create(school=school, number=n, name=f"Semester {n}") for n in SEMESTERS
        }
        scale = GradeScale.objects.create(school=school, name="College 9-point", is_default=True)
        GradeBand.objects.bulk_create([
            GradeBand(school=school, grade_scale=scale, grade=g, min_percent=lo, max_percent=hi, is_pass=ok,
                      grade_point=point)
            for g, lo, hi, ok, point in GRADES
        ])
        scheme = ExamScheme.objects.create(
            school=school, name="B.Tech 2026-27", academic_year=year, grade_scale=scale, passing_percent=33
        )
        scheme.class_levels.set(levels.values())
        self.term = term = Term.objects.create(
            school=school, exam_scheme=scheme, name="Odd Semester 2026", sequence=1, weight_percent=100,
            starts_on=date(2026, 9, 14), ends_on=date(2026, 12, 5),
        )
        components = [
            AssessmentComponent.objects.create(
                school=school, term=term, name=name, code=code, max_marks=maximum, sequence=order
            )
            for order, (name, code, maximum, _) in enumerate(PAPERS, start=1)
        ]
        self.end_term = components[-1]

        self.sections, self.enrolments, self.by_section, exams = [], [], {}, []
        self.teacher_logins, self.student_logins = [], []
        departments, staff = {}, {}
        teacher_names = iter(TEACHER_NAMES)
        admission = 0
        for code, (dept_name, by_semester) in DEPARTMENTS.items():
            department = Department.objects.create(school=school, code=code, name=dept_name)
            teachers = []
            for number in (1, 2, 3):
                first, last = next(teacher_names).split(" ", 1)
                user = self.user(f"teacher.{code.lower()}{number}", Role.TEACHER, first, last)
                Teacher.objects.create(
                    school=school, user=user, department=department, employee_no=f"EMP-{code}{number:02d}"
                )
                teachers.append(user)
                departments[code], staff[code] = department, teachers
                self.teacher_logins.append(user.username)

            subjects = {}
            for semester in SEMESTERS:
                for order, name in enumerate(by_semester[semester], start=1):
                    subjects[(semester, order)] = Subject.objects.create(
                        school=school, class_level=levels[semester], department=department,
                        name=name, code=f"{code}{semester}0{order}", display_order=order, credits=4,
                    )

            serial = 0
            for semester in SEMESTERS:
                for letter in SECTION_LETTERS:
                    section = Section.objects.create(
                        school=school, class_level=levels[semester], name=f"{code}-{letter}"
                    )
                    self.sections.append(section)
                    names = sorted(
                        (rng.choice(FIRST_NAMES), rng.choice(SURNAMES)) for _ in range(per_section)
                    )
                    members = []
                    for roll, (first, last) in enumerate(names, start=1):
                        serial += 1
                        admission += 1
                        username = f"student.{code.lower()}{serial:03d}"
                        user = self.user(username, Role.STUDENT, first, last)
                        student = Student.objects.create(
                            school=school, admission_number=f"COL-{admission:04d}", first_name=first,
                            last_name=last, user=user, department=department, semester=semester,
                            enrollment_no=f"SR26{code}{serial:03d}",
                        )
                        members.append(Enrolment(
                            school=school, student=student, academic_year=year, section=section,
                            roll_number=roll, enrolled_on=date(2026, 7, 1),
                        ))
                        self.student_logins.append(username)
                    Enrolment.objects.bulk_create(members)
                    self.enrolments.extend(members)
                    self.by_section[section.id] = members

                    # Six subject slots per semester pair of sections, two per teacher.
                    for order in (1, 2, 3):
                        subject = subjects[(semester, order)]
                        teacher = teachers[(order - 1 + SEMESTERS.index(semester)) % 3]
                        TeacherAssignment.objects.create(
                            school=school, academic_year=year, teacher=teacher, section=section, subject=subject
                        )
                        for component, (_, _, _, first_day) in zip(components, PAPERS):
                            exams.append(Exam(
                                school=school, academic_year=year, component=component, section=section,
                                subject=subject, held_on=first_day + timedelta(days=2 * (order - 1)),
                                status=Exam.Status.MARKS_UPLOADED,
                            ))

        self.exams = Exam.objects.bulk_create(exams)
        self.teacher_of_paper = {
            (a.section_id, a.subject_id): a.teacher_id
            for a in TeacherAssignment.objects.filter(school=school)
        }
        self.generate_marks()
        self.planted = []
        self.plant_errors()
        self.write_marks()
        self.write_manifest()
        self.write_settings_and_results()
        demo_portal.add(school, year, scale, departments, staff, self.enrolments, self.principal, rng)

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

    # ------------------------------------------------------------------ marks

    def value_for(self, exam, percent):
        return Decimal(round(exam.component.max_marks * Decimal(percent) / 100))

    def generate_marks(self):
        rng = self.rng
        self.ability = {e.id: min(max(rng.gauss(66, 13), 38), 95) for e in self.enrolments}
        self.marks = {}  # (exam_id, enrolment_id) -> Decimal
        offsets = {}
        for exam in self.exams:
            for e in self.by_section[exam.section_id]:
                offset = offsets.setdefault((e.id, exam.subject_id), rng.gauss(0, 7))
                # The floor of 35 keeps naturally generated marks clear of the
                # "one subject far below the rest" rule (low score 25%).
                percent = min(max(self.ability[e.id] + offset + rng.gauss(0, 4), 35), 98)
                self.marks[(exam.id, e.id)] = self.value_for(exam, percent)

    # ------------------------------------------------------------- planting

    def plant(self, code, key, description):
        self.planted.append(
            {"rule": code, "fingerprint": f"T{self.term.id}:{code}:{key}", "description": description}
        )

    def label(self, exam, enrolment=None):
        text = f"{exam.subject.name} {exam.component.name} ({exam.section})"
        if enrolment:
            text = f"{enrolment.student.full_name}, Roll {enrolment.roll_number}: {text}"
        return text

    def end_term_percents(self, enrolment, skip_exam):
        return [
            self.marks[(x.id, enrolment.id)] / x.component.max_marks * 100
            for x in self.exams
            if x.component_id == self.end_term.id
            and x.section_id == enrolment.section_id
            and x.id != skip_exam
            and (x.id, enrolment.id) in self.marks
        ]

    def plant_errors(self):
        rng = self.rng
        protected, reserved = set(), set()  # exam ids, enrolment ids
        end_term = [x for x in self.exams if x.component_id == self.end_term.id]

        def pick_exam(pool):
            exam = rng.choice([x for x in pool if x.id not in protected])
            protected.add(exam.id)
            return exam

        # R01: two papers with no marks at all
        for _ in range(2):
            exam = pick_exam([x for x in self.exams if x.component_id != self.end_term.id])
            for e in self.by_section[exam.section_id]:
                self.marks.pop((exam.id, e.id), None)
            self.plant("R01", f"{exam.id}:-", f"No marks entered: {self.label(exam)}")

        # R15: one value filled down a whole column
        exam = pick_exam(end_term)
        for e in self.by_section[exam.section_id]:
            self.marks[(exam.id, e.id)] = Decimal(35)
        self.plant("R15", f"{exam.id}:-", f"Every student given 35: {self.label(exam)}")

        # R14: section A's column pasted into section B
        for source in rng.sample(end_term, len(end_term)):
            if source.id in protected:
                continue
            target = next(
                (t for t in end_term
                 if t.subject_id == source.subject_id and t.section_id != source.section_id
                 and t.id not in protected),
                None,
            )
            if target is None:
                continue
            by_roll = {e.roll_number: self.marks[(source.id, e.id)] for e in self.by_section[source.section_id]}
            for e in self.by_section[target.section_id]:
                self.marks[(target.id, e.id)] = by_roll[e.roll_number]
                reserved.add(e.id)
            protected.update({source.id, target.id})
            low, high = sorted((source, target), key=lambda x: x.id)
            self.plant("R14", f"{low.id}:{high.id}", f"Column copied from {low.section}: {self.label(high)}")
            break

        def free_pairs():
            return [
                (x, e) for x in self.exams if x.id not in protected
                for e in self.by_section[x.section_id]
                if e.id not in reserved and (x.id, e.id) in self.marks
            ]

        # R13: strong students with one implausibly low end-term paper
        strong = sorted((e for e in self.enrolments if e.id not in reserved), key=lambda e: -self.ability[e.id])
        count = 0
        for e in strong[:80]:
            options = [x for x in end_term if x.section_id == e.section_id and x.id not in protected]
            if not options:
                continue
            exam = rng.choice(options)
            others = self.end_term_percents(e, skip_exam=exam.id)
            if len(others) < 2 or sum(others) / len(others) < 80:
                continue
            self.marks[(exam.id, e.id)] = Decimal(8)
            reserved.add(e.id)
            self.plant("R13", f"{exam.id}:{e.id}", f"Topper given 8/70: {self.label(exam, e)}")
            count += 1
            if count == 4:
                break

        # R12: a zero for a weaker student (not strong enough to also be an outlier)
        weak = [e for e in self.enrolments if e.id not in reserved and self.ability[e.id] < 58]
        rng.shuffle(weak)
        count = 0
        for e in weak:
            options = [x for x in end_term if x.section_id == e.section_id and x.id not in protected]
            if not options:
                continue
            exam = rng.choice(options)
            others = self.end_term_percents(e, skip_exam=exam.id)
            if others and sum(others) / len(others) >= 70:
                continue
            self.marks[(exam.id, e.id)] = Decimal(0)
            reserved.add(e.id)
            self.plant("R12", f"{exam.id}:{e.id}", f"Zero marks: {self.label(exam, e)}")
            count += 1
            if count == 3:
                break

        def take(n):
            chosen = []
            for exam, e in rng.sample(free_pairs(), len(free_pairs())):
                if e.id in reserved:
                    continue
                reserved.add(e.id)
                chosen.append((exam, e))
                if len(chosen) == n:
                    return chosen
            raise CommandError("Not enough students to plant every error.")

        for exam, e in take(8):  # R05: above the maximum
            value = exam.component.max_marks + rng.randint(3, 15)
            self.marks[(exam.id, e.id)] = Decimal(value)
            self.plant("R05", f"{exam.id}:{e.id}", f"{value}/{exam.component.max_marks}: {self.label(exam, e)}")

        for exam, e in take(6):  # R02: a student with no mark in a paper
            del self.marks[(exam.id, e.id)]
            self.plant("R02", f"{exam.id}:{e.id}", f"No mark: {self.label(exam, e)}")

        # R04: marks entered against a student of another section
        count = 0
        for exam in rng.sample(self.exams, len(self.exams)):
            if exam.id in protected:
                continue
            others = [e for e in self.enrolments if e.section_id != exam.section_id and e.id not in reserved]
            stranger = rng.choice(others)
            reserved.add(stranger.id)
            protected.add(exam.id)
            self.marks[(exam.id, stranger.id)] = self.value_for(exam, rng.randint(45, 85))
            self.plant("R04", f"{exam.id}:{stranger.id}",
                       f"{stranger.student.full_name} ({stranger.section}) has marks in {self.label(exam)}")
            count += 1
            if count == 2:
                break

    # ---------------------------------------------------------------- write

    def write_marks(self):
        by_id = {x.id: x for x in self.exams}
        MarkEntry.objects.bulk_create(
            [
                MarkEntry(
                    school=self.school, exam_id=exam_id, enrolment_id=enrolment_id, marks_obtained=value,
                    uploaded_by_id=self.teacher_of_paper[(by_id[exam_id].section_id, by_id[exam_id].subject_id)],
                )
                for (exam_id, enrolment_id), value in self.marks.items()
            ],
            batch_size=1000,
        )
        not_entered = [int(p["fingerprint"].split(":")[2]) for p in self.planted if p["rule"] == "R01"]
        Exam.objects.filter(id__in=not_entered).update(status=Exam.Status.SCHEDULED)

    def write_settings_and_results(self):
        # The demo term still holds planted errors, so it cannot be published.
        # Let demo students see the computed (draft) results anyway; a real
        # college keeps the default and shows published results only.
        SchoolSetting.objects.create(
            school=self.school, key="result.show_unpublished_to_students", value=True
        )
        compute_results(self.term.id)

    def write_manifest(self):
        directory = settings.MEDIA_ROOT / "demo"
        directory.mkdir(parents=True, exist_ok=True)
        for stale in directory.glob(f"planted-{CODE}-term*.json"):
            stale.unlink()  # left by a previous seed whose terms no longer exist
        self.manifest_path = directory / f"planted-{CODE}-term{self.term.id}.json"
        self.manifest_path.write_text(json.dumps(self.planted, indent=2), encoding="utf-8")

    # --------------------------------------------------------------- report

    def report(self):
        by_rule = {}
        for p in self.planted:
            by_rule[p["rule"]] = by_rule.get(p["rule"], 0) + 1
        self.stdout.write(self.style.SUCCESS(
            f"\nCreated the demo college at {timezone.localtime():%H:%M}: {len(DEPARTMENTS)} departments, "
            f"{len(self.sections)} sections, {len(self.enrolments)} students, {len(self.exams)} papers, "
            f"{len(self.marks)} marks."
        ))
        self.stdout.write(f"Planted {len(self.planted)} errors: "
                          + ", ".join(f"{k} x{v}" for k, v in sorted(by_rule.items())))
        self.stdout.write(f"Manifest: {self.manifest_path}\n")
        if settings.DEMO_MODE:
            self.stdout.write("Logins (DEMO_MODE, password for all: " + PASSWORD + ")")
        else:
            path = settings.DEMO_CREDENTIALS_PATH
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["username", "password"])
                writer.writerows(self.credentials)
            self.stdout.write(f"Random passwords written once to {path}")
        self.stdout.write(f"  Teachers ({len(self.teacher_logins)}): " + ", ".join(self.teacher_logins))
        self.stdout.write(
            f"  Students ({len(self.student_logins)}): student.cse001 ... student.cse{len(self.student_logins) // 3:03d}, "
            "and the same for student.ece### and student.me###"
        )
        self.stdout.write(f"  Office (results, validation): {CODE}.principal")
        self.stdout.write("  Django admin: create your own account with  python manage.py createsuperuser")
