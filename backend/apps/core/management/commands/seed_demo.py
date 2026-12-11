"""Builds a realistic demo school with deliberately planted errors.

    python manage.py seed_demo --reset

Creates "Sunrise Public School": by default Classes 1-5 with sections A and B,
30 students each (300), teachers, fees, Term 1 exams with attendance and marks, monthly
attendance - and a known list of errors of every kind the discrepancy engine
detects. The list is saved with the same fingerprints the engine uses, so the
validation screen can show "planted N, found N".

Every login uses the password printed at the end. For the large version of
the demo (Classes 1-10, sections A-D, 1,200 students) add
``--classes 10 --sections 4``.
"""

import itertools
import json
import random
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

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
from apps.exams.models import DailyAttendance, Exam, ExamAttendance, MarkEntry
from apps.fees.models import ExamEligibility, FeeDemand, Payment, PaymentReceipt
from apps.fees.services import compute_eligibility
from apps.reports.models import TermResult
from apps.reports.services import compute_results
from apps.schools.guardians import _free_username
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, GuardianLink, School, Section, Student

CODE = "sunrise"
PASSWORD = "Sunrise@2026"
P = ExamAttendance.Presence

BOYS = ["Aarav", "Vihaan", "Kabir", "Arjun", "Reyansh", "Ayaan", "Ishaan", "Dhruv", "Krish", "Rohan",
        "Yash", "Harsh", "Lakshya", "Parth", "Dev", "Aditya", "Kunal", "Manav", "Pranav", "Tanmay",
        "Veer", "Rudra", "Om", "Shaurya", "Nikhil"]
GIRLS = ["Diya", "Ananya", "Ishita", "Saanvi", "Aadhya", "Myra", "Kavya", "Riya", "Pari", "Anika",
         "Navya", "Tanvi", "Khushi", "Sneha", "Pooja", "Nidhi", "Mahi", "Jiya", "Avni", "Kriti",
         "Shreya", "Muskan", "Vanshika", "Bhavya", "Aaradhya"]
SURNAMES = ["Sharma", "Rathore", "Choudhary", "Joshi", "Mehta", "Singh", "Bhati", "Purohit", "Vyas",
            "Agarwal", "Jain", "Gehlot", "Shekhawat", "Mathur", "Soni", "Bishnoi", "Parihar",
            "Kachhwaha", "Bohra", "Kumawat", "Saini", "Meena", "Jangid", "Sankhla", "Tak"]
TEACHERS = ["Ramesh Bhati", "Sunita Sharma", "Anil Joshi", "Kavita Rathore", "Mahesh Vyas",
            "Rekha Purohit", "Suresh Mathur", "Neelam Choudhary", "Deepak Gehlot", "Asha Jain",
            "Vikram Shekhawat", "Pushpa Soni", "Rajendra Bishnoi", "Manju Parihar", "Gopal Saini",
            "Seema Agarwal", "Naresh Kumawat", "Usha Mehta", "Prakash Jangid", "Lata Sankhla",
            "Hemant Bohra", "Kiran Tak", "Bharat Meena", "Sarita Kachhwaha", "Dinesh Singh",
            "Geeta Vyas", "Mukesh Joshi", "Anita Bhati", "Rakesh Sharma", "Poonam Mathur",
            "Jitendra Rathore", "Sushila Gehlot", "Ashok Purohit", "Meenakshi Jain", "Sanjay Parihar",
            "Nirmala Saini", "Pankaj Soni", "Vandana Agarwal", "Om Prakash Tak", "Shobha Bishnoi",
            "Kailash Choudhary", "Renu Kumawat", "Girdhari Lal Meena", "Savita Bohra", "Arvind Jangid"]

SUBJECTS = {
    "primary": [("English", "ENG"), ("Hindi", "HIN"), ("Mathematics", "MATH"), ("Science", "SCI"), ("Computer", "COMP")],
    "middle": [("English", "ENG"), ("Hindi", "HIN"), ("Mathematics", "MATH"), ("Science", "SCI"),
               ("Social Science", "SST"), ("Sanskrit", "SKT")],
    "secondary": [("English", "ENG"), ("Hindi", "HIN"), ("Mathematics", "MATH"), ("Science", "SCI"),
                  ("Social Science", "SST"), ("Information Technology", "IT")],
}
GRADES = [("A1", 91, 100, True), ("A2", 81, 90, True), ("B1", 71, 80, True), ("B2", 61, 70, True),
          ("C1", 51, 60, True), ("C2", 41, 50, True), ("D", 33, 40, True), ("E", 0, 32, False)]


SECTIONS_PER_TEACHER = 5


def subject_group(number):
    return "primary" if number <= 5 else "middle" if number <= 8 else "secondary"


class Command(BaseCommand):
    help = "Create the Sunrise Public School demo data set with planted errors."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete the existing demo school first.")
        parser.add_argument("--per-section", type=int, default=30)
        # At least 3 classes of 2 sections: some planted errors need two sections of one
        # class (a column copied between them) and a fee-gated class beside an ungated one.
        parser.add_argument("--classes", type=int, default=5, choices=range(3, 11), metavar="3-10",
                            help="Classes 1 to N (default 5).")
        parser.add_argument("--sections", type=int, default=2, choices=range(2, 5), metavar="2-4",
                            help="Sections per class, A onwards (default 2).")
        parser.add_argument("--seed", type=int, default=2026)

    def handle(self, *args, reset, per_section, seed, classes, sections, **options):
        existing = School.objects.filter(code=CODE).first()
        if existing and not reset:
            raise CommandError(f"School '{CODE}' already exists. Re-run with --reset to rebuild it.")
        self.rng = random.Random(seed)
        with transaction.atomic():
            if existing:
                existing.delete()
                self.stdout.write("Deleted the previous demo school.")
            self.build(per_section, classes, sections)
        self.classes = classes
        self.report()

    # ------------------------------------------------------------------ build

    def build(self, per_section, classes=5, section_count=2):
        rng = self.rng
        self.school = school = School.objects.create(
            name="Sunrise Public School",
            code=CODE,
            board="cbse",
            address="Residency Road, Sardarpura",
            city="Jodhpur",
            state="Rajasthan",
            contact_email="office@sunrise.example.com",
            contact_phone="9829012345",
            minimum_attendance_percent=75,
            fee_gate_enabled=True,
            # Fees block the exam from the top two classes (9 and 10 in the full
            # demo) and only withhold the report card below that, as the RTE Act asks.
            fee_gate_from_class=max(1, classes - 1),
        )
        self.year = year = AcademicYear.objects.create(
            school=school, name="2026-27", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31), is_current=True
        )
        self.password_hash = make_password(PASSWORD)
        self.principal = self.user("principal", Role.PRINCIPAL, "Meera", "Vyas")
        self.user("admin", Role.ADMIN, "Rajesh", "Purohit")
        self.user("accountant", Role.ACCOUNTANT, "Sunita", "Bhati")

        # The named list first, then generated names: about 70 teachers are needed.
        teachers = itertools.chain(
            TEACHERS, (f"{first} {last}" for last in SURNAMES for first in BOYS + GIRLS)
        )
        levels, sections = [], []
        for number in range(1, classes + 1):
            level = ClassLevel.objects.create(school=school, number=number)
            levels.append(level)
            for name in "ABCD"[:section_count]:
                first, *rest = next(teachers).split(" ", 1)
                teacher = self.user("", Role.CLASS_TEACHER, first, rest[0] if rest else "", by_name=True)
                if number == min(3, classes) and name == "A":
                    self.sample_class_teacher = (teacher.username, f"{number}-{name}")
                sections.append(Section.objects.create(
                    school=school, class_level=level, name=name, class_teacher=teacher, room_number=f"{number}{name}"
                ))
        self.sections = sections

        # Grading and exam structure
        scale = GradeScale.objects.create(school=school, name="CBSE 9-point", is_default=True)
        GradeBand.objects.bulk_create([
            GradeBand(school=school, grade_scale=scale, grade=g, min_percent=lo, max_percent=hi, is_pass=ok)
            for g, lo, hi, ok in GRADES
        ])
        scheme = ExamScheme.objects.create(
            school=school, name="Sunrise Scheme 2026-27", academic_year=year, grade_scale=scale, passing_percent=33
        )
        scheme.class_levels.set(levels)
        self.term = term = Term.objects.create(
            school=school, exam_scheme=scheme, name="Term 1", sequence=1, weight_percent=50,
            starts_on=date(2026, 9, 14), ends_on=date(2026, 9, 26),
        )
        term2 = Term.objects.create(
            school=school, exam_scheme=scheme, name="Term 2", sequence=2, weight_percent=50,
            starts_on=date(2027, 3, 1), ends_on=date(2027, 3, 20),
        )
        # One paper per term for now: periodic tests are left out of the demo.
        hy = AssessmentComponent.objects.create(school=school, term=term, name="Half Yearly Exam", code="HY", max_marks=80, sequence=1)
        an = AssessmentComponent.objects.create(school=school, term=term2, name="Annual Exam", code="AN", max_marks=80, sequence=1)
        self.hy = hy
        self.term2, self.term2_components = term2, (an,)

        # Subjects and their teachers. Every section has exactly one class teacher, and each
        # class teacher also teaches a subject in three OTHER sections (never their own), as
        # happens in a real school. In every section three of the subjects are taught by such
        # visiting class teachers and the rest by the dedicated subject teachers.
        subjects = {}
        for level in levels:
            for order, (name, code) in enumerate(SUBJECTS[subject_group(level.number)], start=1):
                subjects[(level.id, code)] = Subject.objects.create(
                    school=school, class_level=level, name=name, code=code, display_order=order
                )
        pools = {}
        assignments = []
        class_teacher_slots = {}
        for position, section in enumerate(sections):
            level_subjects = [s for (level_id, _), s in subjects.items() if level_id == section.class_level_id]
            givers_here = set()
            for step in range(3):
                # Class teachers of the sections 1, 2 and 3 classes back (wrapping round).
                giver = sections[(position - section_count * (step + 1)) % len(sections)]
                if giver.id == section.id or giver.id in givers_here:
                    continue  # tiny demos: never their own section, never twice in one section
                givers_here.add(giver.id)
                subject = level_subjects[(position + step) % len(level_subjects)]
                class_teacher_slots[(section.id, subject.id)] = giver.class_teacher
        for section in sections:
            for (level_id, code), subject in subjects.items():
                if level_id != section.class_level_id:
                    continue
                visiting = class_teacher_slots.get((section.id, subject.id))
                if visiting is not None:
                    assignments.append(TeacherAssignment(
                        school=school, academic_year=year, teacher=visiting, section=section, subject=subject,
                    ))
                    continue
                pool = pools.setdefault(code, [])
                if not pool or pool[-1][1] >= SECTIONS_PER_TEACHER:
                    first, *rest = next(teachers).split(" ", 1)
                    pool.append([self.user("", Role.SUBJECT_TEACHER, first, rest[0] if rest else "", by_name=True), 0])
                    if code == "MATH" and len(pool) == 1:
                        self.sample_math_teacher = pool[0][0].username
                pool[-1][1] += 1
                assignments.append(TeacherAssignment(
                    school=school, academic_year=year, teacher=pool[-1][0], section=section, subject=subject
                ))
        TeacherAssignment.objects.bulk_create(assignments)

        # Students and enrolments
        students, plan = [], []
        serial = 0
        for section in sections:
            number = section.class_level.number
            kids = []
            for _ in range(per_section):
                girl = rng.random() < 0.48
                first = rng.choice(GIRLS if girl else BOYS)
                last = rng.choice(SURNAMES)
                kids.append((first, last, girl))
            kids.sort(key=lambda k: (k[0], k[1]))
            for roll, (first, last, girl) in enumerate(kids, start=1):
                serial += 1
                parent = rng.choice(["Mr.", "Mrs."])
                students.append(Student(
                    school=school,
                    admission_number=f"SPS-{serial:04d}",
                    first_name=first,
                    last_name=last,
                    gender="female" if girl else "male",
                    date_of_birth=date(2026 - 5 - number, rng.randint(1, 12), rng.randint(1, 28)),
                    guardian_name=f"{parent} {rng.choice(BOYS if parent == 'Mr.' else GIRLS)} {last}",
                    guardian_phone=f"9{rng.randint(100000000, 999999999)}",
                    guardian_email=(
                        f"{first.lower()}.{last.lower()}{serial}@example.com" if rng.random() < 0.7 else ""
                    ),
                ))
                plan.append((section, roll))
        Student.objects.bulk_create(students, batch_size=500)
        enrolments = Enrolment.objects.bulk_create([
            Enrolment(school=school, student=s, academic_year=year, section=sec, roll_number=roll,
                      enrolled_on=date(2026, 4, 1))
            for s, (sec, roll) in zip(students, plan)
        ], batch_size=500)
        for e, s, (sec, _) in zip(enrolments, students, plan):
            e.student, e.section = s, sec
        self.enrolments = enrolments
        self.by_section = {}
        for e in enrolments:
            self.by_section.setdefault(e.section_id, []).append(e)

        self.build_fees()
        compute_eligibility(school, term, enrolments)
        self.build_overrides()
        self.decisions = {d.enrolment_id: d for d in ExamEligibility.objects.filter(school=school, term=term)}

        # Exams: one per section x subject x Term 1 component
        exams = []
        for section in sections:
            for (level_id, code), subject in subjects.items():
                if level_id != section.class_level_id:
                    continue
                offset = subject.display_order - 1
                exams.append(Exam(school=school, academic_year=year, component=hy, section=section,
                                  subject=subject, held_on=date(2026, 9, 14) + timedelta(days=2 * offset),
                                  status=Exam.Status.MARKS_UPLOADED))
        self.exams = Exam.objects.bulk_create(exams, batch_size=500)
        for exam in self.exams:
            exam.component = hy

        self.generate_marks()
        self.planted = []
        self.plant_errors()
        self.write_exam_data()
        self.build_term2(subjects)
        self.write_daily_attendance()
        self.build_student_logins()
        self.write_manifest()

    def build_student_logins(self, count=5):
        """Gives one unpaid student from each of the first classes their own login.

        Same rule as the real \"Create student logins\" button: the username is the
        student's name and the password their roll number. These are left usable
        straight away (no forced password change) so the demo can be tried at once.
        """
        picked, seen = [], set()
        # Students who have paid nothing, so the demo can pay their fees (and see
        # a held report card come free). Fall back to anyone if a class has none.
        unpaid_first = sorted(self.enrolments, key=lambda e: self.fee_profile.get(e.id) != "unpaid")
        for e in unpaid_first:
            if e.section.class_level_id in seen:
                continue
            seen.add(e.section.class_level_id)
            picked.append(e)
            if len(picked) == count:
                break
        # A sixth student who has paid everything and has published Term 1 and
        # Term 2 results, so the report-card View / Download buttons can be tried.
        card = self._student_with_published_report_card(seen_class=3)
        if card is not None:
            picked.append(card)
            self._add_receipts(card)
        self.demo_students = []
        for e in picked:
            name = _free_username(self.school, e.student)
            user = User.objects.create_staff_user(
                school=self.school, role=Role.STUDENT, short_username=name,
                password=str(e.roll_number), first_name=e.student.first_name, last_name=e.student.last_name,
                must_change_password=False,
            )
            GuardianLink.objects.create(school=self.school, user=user, student=e.student)
            self.demo_students.append((user.username, e.roll_number, e.student.full_name, str(e.section)))

    def _add_receipts(self, enrolment):
        """Gives a fully paid student a receipt for each payment they made.

        The seed records fee payments directly, which the portal's receipt list
        does not show. A receipt per payment (dated when it was paid, flagged as
        demo) lets that list be tried too.
        """
        owed = sum((d.amount_due for d in FeeDemand.objects.filter(
            school=self.school, enrolment=enrolment)), Decimal("0"))
        for payment in Payment.objects.filter(
            school=self.school, fee_demand__enrolment=enrolment, receipt__isnull=True
        ).order_by("paid_on", "id"):
            owed -= payment.amount
            receipt = PaymentReceipt.objects.create(
                school=self.school, enrolment=enrolment, amount=payment.amount, mode=payment.mode,
                reference=payment.reference, balance_after=owed, is_demo=True,
            )
            # created_at is set automatically; back-date it to the day it was paid.
            paid_at = timezone.make_aware(datetime.combine(payment.paid_on, time(11, 0)))
            PaymentReceipt.objects.filter(pk=receipt.pk).update(created_at=paid_at)
            Payment.objects.filter(pk=payment.pk).update(receipt=receipt)

    def _student_with_published_report_card(self, seen_class):
        """Computes both terms for one section and publishes one paid student's results.

        Only that student's results are published; the rest of the school stays
        in draft, so the principal still has results to review and publish.
        """
        paid = [e for e in self.enrolments
                if e.section.class_level.number == seen_class and self.fee_profile.get(e.id) == "paid"]
        if not paid:
            return None
        terms = (self.term, self.term2)
        # Term 1 carries the planted errors, so a whole section can be incomplete
        # (e.g. one exam never uploaded). Look in every section of the class.
        for term in terms:
            for section in {e.section for e in paid}:
                compute_results(self.school, term, section=section)
        ready = {}
        for term in terms:
            ready[term.id] = {r.enrolment_id: r for r in TermResult.objects.filter(
                school=self.school, term=term, enrolment__in=[e.id for e in paid],
                status=TermResult.Status.DRAFT,
            ).exclude(outcome=TermResult.Outcome.INCOMPLETE)}
        for e in paid:
            if all(e.id in ready[t.id] for t in terms):
                for t in terms:
                    result = ready[t.id][e.id]
                    result.status = TermResult.Status.PUBLISHED
                    result.published_by = self.principal
                    result.published_at = timezone.now()
                    result.save(update_fields=["status", "published_by", "published_at"])
                return e
        return None

    def user(self, short, role, first, last, by_name=False):
        """Creates a login. Teachers get their own name as the username (``sunrise.rameshbhati``),
        with a number added if two teachers share a name."""
        used = self.__dict__.setdefault("used_usernames", set())
        if by_name:
            base = re.sub(r"[^a-z0-9]", "", f"{first}{last}".lower()) or "teacher"
            short, n = base, 2
            while short in used:
                short, n = f"{base}{n}", n + 1
        used.add(short)
        return User.objects.create(
            username=f"{CODE}.{short}", password=self.password_hash, school=self.school, role=role,
            first_name=first, last_name=last, phone=f"98{self.rng.randint(10000000, 99999999)}",
        )

    def build_fees(self):
        rng = self.rng
        demands, payments = [], []
        self.fee_profile = {}
        for e in self.enrolments:
            number = e.section.class_level.number
            t1 = Decimal(9000 + number * 600)
            demands.append(FeeDemand(school=self.school, academic_year=self.year, enrolment=e,
                                     label="Term 1 Fees", amount_due=t1, due_date=date(2026, 7, 15)))
            demands.append(FeeDemand(school=self.school, academic_year=self.year, enrolment=e,
                                     label="Term 2 Fees", amount_due=t1, due_date=date(2026, 12, 15)))
            roll = rng.random()
            self.fee_profile[e.id] = "paid" if roll < 0.9 else "partial" if roll < 0.94 else "unpaid"
        FeeDemand.objects.bulk_create(demands, batch_size=500)
        for demand in demands:
            if demand.label != "Term 1 Fees":
                continue
            profile = self.fee_profile[demand.enrolment_id]
            if profile == "unpaid":
                continue
            amount = demand.amount_due if profile == "paid" else (demand.amount_due / 2).quantize(Decimal("1"))
            payments.append(Payment(
                school=self.school, fee_demand=demand, amount=amount,
                paid_on=date(2026, 7, rng.randint(1, 14)), mode=rng.choice(["cash", "upi", "bank_transfer"]),
                reference=f"RCPT-{demand.enrolment_id:05d}",
            ))
        Payment.objects.bulk_create(payments, batch_size=500)

    def build_overrides(self):
        blocked = list(
            ExamEligibility.objects.filter(school=self.school, term=self.term, decision=ExamEligibility.Decision.BLOCKED)
            .select_related("enrolment__student").order_by("enrolment_id")
        )
        reasons = [
            "Father hospitalised in August; family has given a written undertaking to pay by 31 October.",
            "Fee concession application under review by the management committee.",
        ]
        for decision, reason in zip(blocked, reasons):
            decision.overridden_by = self.principal
            decision.override_reason = reason
            decision.overridden_at = decision.computed_at
            decision.save(update_fields=["overridden_by", "override_reason", "overridden_at"])

    def may_sit(self, enrolment_id):
        d = self.decisions.get(enrolment_id)
        return d is None or d.may_sit_exam

    def generate_marks(self):
        rng = self.rng
        self.ability = {e.id: min(max(rng.gauss(68, 12), 35), 97) for e in self.enrolments}
        self.att, self.marks = {}, {}  # (exam_id, enrolment_id) -> presence / (value, is_absent)
        subject_offset = {}
        for exam in self.exams:
            for e in self.by_section[exam.section_id]:
                key = (exam.id, e.id)
                if not self.may_sit(e.id):
                    self.att[key], self.marks[key] = P.NOT_ELIGIBLE, (None, True)
                    continue
                if rng.random() < 0.015:
                    self.att[key], self.marks[key] = P.ABSENT, (None, True)
                    continue
                offset = subject_offset.setdefault((e.id, exam.subject_id), rng.gauss(0, 7))
                percent = min(max(self.ability[e.id] + offset + rng.gauss(0, 4), 20), 99)
                value = Decimal(round(exam.component.max_marks * Decimal(percent) / 100))
                self.att[key], self.marks[key] = P.PRESENT, (value, False)

    # ------------------------------------------------------------- planting

    def fingerprint(self, code, key):
        return f"T{self.term.id}:{code}:{key}"

    def plant(self, code, key, description):
        self.planted.append({"rule": code, "fingerprint": self.fingerprint(code, key), "description": description})

    def label(self, exam_id, enrolment_id=None):
        exam = self.exam_by_id[exam_id]
        text = f"{exam.subject.name} {exam.component.name} ({exam.section})"
        if enrolment_id:
            e = self.enrolment_by_id[enrolment_id]
            text = f"{e.student.full_name}, Roll {e.roll_number}: {text}"
        return text

    def main_percents(self, enrolment_id, skip_exam=None):
        values = []
        for exam in self.exams:
            if exam.component_id != self.hy.id or exam.id == skip_exam:
                continue
            value, absent = self.marks.get((exam.id, enrolment_id), (None, True))
            if not absent and value is not None:
                values.append(value / Decimal(80) * 100)
        return values

    def plant_errors(self):
        rng = self.rng
        self.exam_by_id = {e.id: e for e in self.exams}
        self.enrolment_by_id = {e.id: e for e in self.enrolments}
        protected_exams, reserved_students, used = set(), set(), set()

        hy_exams = [e for e in self.exams if e.component_id == self.hy.id]

        def pick_exam(pool):
            choices = [e for e in pool if e.id not in protected_exams]
            exam = rng.choice(choices)
            protected_exams.add(exam.id)
            return exam

        # R01: two papers never uploaded
        for _ in range(2):
            exam = pick_exam(hy_exams)
            for e in self.by_section[exam.section_id]:
                self.att.pop((exam.id, e.id), None)
                self.marks.pop((exam.id, e.id), None)
            self.plant("R01", f"{exam.id}:-", f"Not uploaded: {self.label(exam.id)}")

        # R15: one value filled down a whole column
        exam = pick_exam(hy_exams)
        for e in self.by_section[exam.section_id]:
            if self.marks.get((exam.id, e.id), (None, True))[1] is False:
                self.marks[(exam.id, e.id)] = (Decimal(40), False)
        self.plant("R15", f"{exam.id}:-", f"Every student given 40: {self.label(exam.id)}")

        # R14: one section's column pasted into another section of the same class
        candidates = list(hy_exams)
        rng.shuffle(candidates)
        for source in candidates:
            if source.id in protected_exams:
                continue
            target = next(
                (t for t in hy_exams if t.subject_id == source.subject_id and t.section_id != source.section_id
                 and t.id not in protected_exams), None)
            if target is None:
                continue
            src = {e.roll_number: self.marks.get((source.id, e.id)) for e in self.by_section[source.section_id]}
            changes = {}
            for e in self.by_section[target.section_id]:
                s, t = src.get(e.roll_number), self.marks.get((target.id, e.id))
                if s and t and not s[1] and not t[1]:
                    changes[e.id] = s
            # Skip a pairing that would also make a strong student look like a
            # one-subject outlier; the demo should show exactly what was planted.
            if any(
                (others := self.main_percents(eid, skip_exam=target.id))
                and sum(others) / len(others) >= 75 and value[0] / Decimal(80) * 100 <= 25
                for eid, value in changes.items()
            ) or len(changes) < 10:
                continue
            for eid, value in changes.items():
                self.marks[(target.id, eid)] = value
            protected_exams.update({source.id, target.id})
            low, high = sorted((source.id, target.id))
            self.plant("R14", f"{low}:{high}", f"Column copied from {self.exam_by_id[source.id].section}: "
                                               f"{self.label(target.id)}")
            break

        def eligible_students(predicate=lambda e: True):
            return [e for e in self.enrolments
                    if e.id not in reserved_students and self.may_sit(e.id) and predicate(e)]

        # R09: blocked students who were let in anyway
        blocked = [e for e in self.enrolments if not self.may_sit(e.id)]
        for e in rng.sample(blocked, min(3, len(blocked))):
            reserved_students.add(e.id)
            for exam in self.exams:
                if exam.section_id != e.section_id or exam.id in protected_exams:
                    continue
                pct = min(max(self.ability[e.id] + rng.gauss(0, 6), 25), 95)
                self.att[(exam.id, e.id)] = P.PRESENT
                self.marks[(exam.id, e.id)] = (Decimal(round(exam.component.max_marks * Decimal(pct) / 100)), False)
            outstanding = self.decisions[e.id].outstanding_amount
            self.plant("R09", f"-:{e.id}", f"{e.student.full_name} ({e.section}) sat exams with Rs. {outstanding} unpaid")

        # R16: a student absent from every paper
        e = rng.choice(eligible_students(lambda x: all(
            ex.id not in protected_exams for ex in self.exams if ex.section_id == x.section_id)))
        reserved_students.add(e.id)
        for exam in self.exams:
            if exam.section_id == e.section_id:
                self.att[(exam.id, e.id)], self.marks[(exam.id, e.id)] = P.ABSENT, (None, True)
        self.plant("R16", f"-:{e.id}", f"{e.student.full_name} ({e.section}) absent from every paper")

        # R13: strong students with one implausibly low paper
        strong = sorted(eligible_students(), key=lambda x: -self.ability[x.id])[:60]
        rng.shuffle(strong)
        count = 0
        for e in strong:
            options = [ex for ex in hy_exams if ex.section_id == e.section_id and ex.id not in protected_exams
                       and self.marks.get((ex.id, e.id), (None, True))[1] is False]
            if not options:
                continue
            exam = rng.choice(options)
            others = self.main_percents(e.id, skip_exam=exam.id)
            if len(others) < 2 or sum(others) / len(others) < 80:
                continue
            self.marks[(exam.id, e.id)] = (Decimal(10), False)
            reserved_students.add(e.id)
            used.add((exam.id, e.id))
            self.plant("R13", f"{exam.id}:{e.id}", f"Topper given 10/80: {self.label(exam.id, e.id)}")
            count += 1
            if count == 4:
                break

        # R12: zero recorded for a present, weaker student (not an outlier)
        weak = [x for x in eligible_students() if self.ability[x.id] < 55]
        rng.shuffle(weak)
        count = 0
        for e in weak:
            options = [ex for ex in hy_exams if ex.section_id == e.section_id and ex.id not in protected_exams
                       and self.marks.get((ex.id, e.id), (None, True))[1] is False]
            if not options:
                continue
            exam = rng.choice(options)
            others = self.main_percents(e.id, skip_exam=exam.id)
            if others and sum(others) / len(others) >= 70:
                continue
            self.marks[(exam.id, e.id)] = (Decimal(0), False)
            reserved_students.add(e.id)
            used.add((exam.id, e.id))
            self.plant("R12", f"{exam.id}:{e.id}", f"Zero while present: {self.label(exam.id, e.id)}")
            count += 1
            if count == 2:
                break

        def pick_pairs(pool, n):
            pairs = [(ex, e) for ex in pool if ex.id not in protected_exams
                     for e in self.by_section[ex.section_id]
                     if e.id not in reserved_students and (ex.id, e.id) not in used
                     and self.att.get((ex.id, e.id)) == P.PRESENT
                     and self.marks.get((ex.id, e.id), (None, True))[1] is False]
            chosen = rng.sample(pairs, n)
            used.update((ex.id, e.id) for ex, e in chosen)
            return chosen

        for exam, e in pick_pairs(hy_exams, 8):  # R05 above maximum
            value = exam.component.max_marks + rng.randint(3, 15)
            self.marks[(exam.id, e.id)] = (Decimal(value), False)
            self.plant("R05", f"{exam.id}:{e.id}", f"{value}/{exam.component.max_marks}: {self.label(exam.id, e.id)}")
        for exam, e in pick_pairs(self.exams, 12):  # R07 absent but marks
            self.att[(exam.id, e.id)] = P.ABSENT
            self.plant("R07", f"{exam.id}:{e.id}", f"Absent with marks: {self.label(exam.id, e.id)}")
        for exam, e in pick_pairs(self.exams, 5):  # R02 present, marks missing
            del self.marks[(exam.id, e.id)]
            self.plant("R02", f"{exam.id}:{e.id}", f"Marks missing: {self.label(exam.id, e.id)}")
        for exam, e in pick_pairs(self.exams, 3):  # R08 present but AB
            self.marks[(exam.id, e.id)] = (None, True)
            self.plant("R08", f"{exam.id}:{e.id}", f"Present but AB: {self.label(exam.id, e.id)}")
        for exam, e in pick_pairs(self.exams, 3):  # R03 attendance record missing
            del self.att[(exam.id, e.id)]
            self.plant("R03", f"{exam.id}:{e.id}", f"No attendance record: {self.label(exam.id, e.id)}")

        # R04: marks entered against a student of another section
        count = 0
        for exam in rng.sample(hy_exams, len(hy_exams)):
            if exam.id in protected_exams:
                continue
            others = [s for s in self.sections if s.class_level_id == exam.section.class_level_id and s.id != exam.section_id]
            stranger = rng.choice(self.by_section[rng.choice(others).id])
            if stranger.id in reserved_students or not self.may_sit(stranger.id):
                continue
            self.marks[(exam.id, stranger.id)] = (Decimal(rng.randint(30, 70)), False)
            protected_exams.add(exam.id)
            self.plant("R04", f"{exam.id}:{stranger.id}",
                       f"{stranger.student.full_name} ({stranger.section}) has marks in {self.label(exam.id)}")
            count += 1
            if count == 2:
                break

        # R10: chronic low attendance
        self.low_attendance = set()
        for e in rng.sample(eligible_students(), 6):
            reserved_students.add(e.id)
            self.low_attendance.add(e.id)
            self.plant("R10", f"-:{e.id}", f"Attendance below 75%: {e.student.full_name} ({e.section})")

    # ---------------------------------------------------------------- write

    def write_exam_data(self):
        ExamAttendance.objects.bulk_create([
            ExamAttendance(school=self.school, exam_id=exam_id, enrolment_id=eid, presence=presence)
            for (exam_id, eid), presence in self.att.items()
        ], batch_size=1000)
        MarkEntry.objects.bulk_create([
            MarkEntry(school=self.school, exam_id=exam_id, enrolment_id=eid,
                      marks_obtained=None if absent else value, is_absent=absent)
            for (exam_id, eid), (value, absent) in self.marks.items()
        ], batch_size=1000)
        not_uploaded = {p["fingerprint"].split(":")[2] for p in self.planted if p["rule"] == "R01"}
        Exam.objects.filter(id__in=[int(x) for x in not_uploaded]).update(status=Exam.Status.SCHEDULED)

    def write_daily_attendance(self):
        rng = self.rng
        # April 2026 to February 2027: the whole session up to the annual exam.
        working = {(2026, 4): 22, (2026, 5): 20, (2026, 6): 12, (2026, 7): 25, (2026, 8): 24,
                   (2026, 9): 23, (2026, 10): 21, (2026, 11): 22, (2026, 12): 19, (2027, 1): 20,
                   (2027, 2): 22}
        rows = []
        for e in self.enrolments:
            rate = rng.uniform(0.55, 0.70) if e.id in self.low_attendance else rng.uniform(0.82, 0.99)
            for (year, month), days in working.items():
                rows.append(DailyAttendance(school=self.school, enrolment=e, month=month, year=year,
                                            working_days=days, days_present=min(days, round(days * rate))))
        DailyAttendance.objects.bulk_create(rows, batch_size=1000)

    def build_term2(self, subjects):
        """Term 2: fees, eligibility, exams and clean marks (no planted errors).

        Families who paid Term 1 in full also pay Term 2; the rest still owe
        and stay blocked or withheld, so the annual result shows the fee gate's
        consequence too.
        """
        rng = self.rng
        term2, (an,) = self.term2, self.term2_components
        Payment.objects.bulk_create([
            Payment(school=self.school, fee_demand=d, amount=d.amount_due,
                    paid_on=date(2026, 12, rng.randint(1, 14)), mode=rng.choice(["cash", "upi", "bank_transfer"]),
                    reference=f"RCPT2-{d.enrolment_id:05d}")
            for d in FeeDemand.objects.filter(school=self.school, label="Term 2 Fees")
            if self.fee_profile[d.enrolment_id] == "paid"
        ], batch_size=500)
        compute_eligibility(self.school, term2, self.enrolments)
        decisions = {d.enrolment_id: d for d in ExamEligibility.objects.filter(school=self.school, term=term2)}

        exams = []
        for section in self.sections:
            for (level_id, _), subject in subjects.items():
                if level_id != section.class_level_id:
                    continue
                offset = subject.display_order - 1
                exams.append(Exam(school=self.school, academic_year=self.year, component=an, section=section,
                                  subject=subject, held_on=date(2027, 3, 1) + timedelta(days=2 * offset),
                                  status=Exam.Status.MARKS_UPLOADED))
        exams = Exam.objects.bulk_create(exams, batch_size=500)

        attendance, marks = [], []
        offsets = {}
        for exam in exams:
            maximum = an.max_marks
            for e in self.by_section[exam.section_id]:
                d = decisions.get(e.id)
                if d is not None and not d.may_sit_exam:
                    presence, value, absent = P.NOT_ELIGIBLE, None, True
                elif rng.random() < 0.015:
                    presence, value, absent = P.ABSENT, None, True
                else:
                    offset = offsets.setdefault((e.id, exam.subject_id), rng.gauss(0, 7))
                    percent = min(max(self.ability[e.id] + offset + rng.gauss(0, 5), 15), 99)
                    presence, value, absent = P.PRESENT, Decimal(round(maximum * Decimal(percent) / 100)), False
                attendance.append(ExamAttendance(school=self.school, exam=exam, enrolment=e, presence=presence))
                marks.append(MarkEntry(school=self.school, exam=exam, enrolment=e,
                                       marks_obtained=value, is_absent=absent))
        ExamAttendance.objects.bulk_create(attendance, batch_size=1000)
        MarkEntry.objects.bulk_create(marks, batch_size=1000)
        self.term2_exam_count, self.term2_mark_count = len(exams), len(marks)

    def write_manifest(self):
        directory = settings.MEDIA_ROOT / "demo"
        directory.mkdir(parents=True, exist_ok=True)
        for stale in directory.glob(f"planted-{CODE}-term*.json"):
            stale.unlink()  # left by a previous seed whose terms no longer exist
        path = directory / f"planted-{CODE}-term{self.term.id}.json"
        path.write_text(json.dumps(self.planted, indent=2), encoding="utf-8")
        self.manifest_path = path

    # --------------------------------------------------------------- report

    def report(self):
        by_rule = {}
        for p in self.planted:
            by_rule[p["rule"]] = by_rule.get(p["rule"], 0) + 1
        self.stdout.write(self.style.SUCCESS(
            f"\nCreated {self.school.name}: {len(self.sections)} sections, {len(self.enrolments)} students, "
            f"Term 1: {len(self.exams)} exams, {len(self.marks)} mark entries. "
            f"Term 2: {self.term2_exam_count} exams, {self.term2_mark_count} mark entries (no planted errors)."
        ))
        self.stdout.write(f"Planted {len(self.planted)} errors: "
                          + ", ".join(f"{k} x{v}" for k, v in sorted(by_rule.items())))
        self.stdout.write(f"Manifest: {self.manifest_path}\n")
        self.stdout.write("Logins (password for all: " + PASSWORD + ")")
        for username, role in [
            (f"{CODE}.principal", "Principal - everything, overrides, publishing"),
            (f"{CODE}.admin", "School admin"),
            (f"{CODE}.accountant", "Accountant - fees"),
            (self.sample_class_teacher[0], f"Class teacher of {self.sample_class_teacher[1]}"),
            (self.sample_math_teacher, "Mathematics teacher"),
        ]:
            self.stdout.write(f"  {username:24} {role}")
        self.stdout.write("\nStudent logins (username = name, password = roll number):")
        for username, roll, name, section in self.demo_students:
            self.stdout.write(f"  {username:24} password {roll:<3} {name}, {section}")
