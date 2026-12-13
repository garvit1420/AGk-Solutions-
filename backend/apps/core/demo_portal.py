"""The student portal part of the demo college, added by ``seed_demo``.

A published earlier semester (with lab subjects, a few backlogs and a few
missing papers), fee demands in every state, a few queries and one answer sheet
to view. The earlier semester is its own session and term, so the planted
errors of the current term are unaffected.
"""

import io
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pymupdf
from django.utils import timezone
from PIL import Image, ImageDraw

from apps.academics.models import AssessmentComponent, ExamScheme, Subject, TeacherAssignment, Term
from apps.core.models import SchoolSetting
from apps.exams.models import Exam, MarkEntry
from apps.fees.models import FeeDemand, Payment
from apps.fees.services import apply_payment
from apps.queries import copies, services
from apps.queries.models import ResultQuery
from apps.reports.models import SubjectResult, TermResult
from apps.reports.services.compute import compute_results
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, Section, Teacher

LABS = {"CSE": "Programming Laboratory", "ECE": "Electronics Laboratory", "ME": "Workshop Practice"}
THEORY = {
    "CSE": ["Programming Fundamentals", "Engineering Mathematics", "Computer Organisation"],
    "ECE": ["Circuit Theory", "Engineering Mathematics", "Semiconductor Physics"],
    "ME": ["Engineering Drawing", "Engineering Mathematics", "Engineering Physics"],
}
#: name, code, part, maximum
PAPERS = [("Midterm", "MID", "internal", 30), ("End Term", "END", "external", 70),
          ("Practical", "PRA", "practical", 50)]


def add(school, current_year, scale, departments, teachers, enrolments, principal, rng):
    """``departments``: code -> Department; ``teachers``: code -> [User];
    ``enrolments``: the current-session enrolments, grouped by their sections."""
    previous = _previous_semester(school, scale, departments, teachers, enrolments, principal, rng)
    _fees(school, current_year, enrolments, principal)
    _queries(school, previous, departments, teachers, enrolments)
    SchoolSetting.objects.create(school=school, key="copy_view.enabled", value=True)
    SchoolSetting.objects.create(school=school, key="feature.fees", value=True)


def _previous_semester(school, scale, departments, teachers, enrolments, principal, rng):
    year = AcademicYear.objects.create(
        school=school, name="2025-26", start_date=date(2025, 7, 1), end_date=date(2026, 6, 30)
    )
    numbers = sorted({e.section.class_level.number - 1 for e in enrolments})
    levels = {
        n: ClassLevel.objects.create(school=school, number=n, name=f"Semester {n}") for n in numbers
    }
    scheme = ExamScheme.objects.create(
        school=school, name="B.Tech 2025-26", academic_year=year, grade_scale=scale, passing_percent=33
    )
    scheme.class_levels.set(levels.values())
    term = Term.objects.create(
        school=school, exam_scheme=scheme, name="Even Semester 2026", sequence=1, weight_percent=100,
        starts_on=date(2026, 1, 12), ends_on=date(2026, 5, 20),
    )
    components = {
        part: AssessmentComponent.objects.create(
            school=school, term=term, name=name, code=code, part=part, max_marks=maximum, sequence=order
        )
        for order, (name, code, part, maximum) in enumerate(PAPERS, start=1)
    }

    groups = {}
    for enrolment in enrolments:
        groups.setdefault(enrolment.section_id, []).append(enrolment)

    subjects, marks = {}, []
    for members in groups.values():
        now_section = members[0].section
        code, letter = now_section.name.split("-")
        number = now_section.class_level.number - 1
        if (code, number) not in subjects:
            names = THEORY[code] + [LABS[code]]
            subjects[(code, number)] = [
                Subject.objects.create(
                    school=school, class_level=levels[number], department=departments[code],
                    name=f"{name} {number}", code=f"{code}{number}0{order}", display_order=order,
                    credits=2 if name == LABS[code] else 4,
                    course_type=(
                        Subject.CourseType.PRACTICAL if name == LABS[code] else Subject.CourseType.THEORY
                    ),
                )
                for order, name in enumerate(names, start=1)
            ]
        section = Section.objects.create(school=school, class_level=levels[number], name=now_section.name)
        earlier = [
            Enrolment(
                school=school, student=e.student, academic_year=year, section=section,
                roll_number=e.roll_number, enrolled_on=date(2025, 7, 1),
            )
            for e in members
        ]
        Enrolment.objects.bulk_create(earlier)

        for index, subject in enumerate(subjects[(code, number)]):
            teacher = teachers[code][index % len(teachers[code])]
            TeacherAssignment.objects.create(
                school=school, academic_year=year, teacher=teacher, section=section, subject=subject
            )
            lab = subject.course_type == Subject.CourseType.PRACTICAL
            for part in ("internal", "practical") if lab else ("internal", "external"):
                exam = Exam.objects.create(
                    school=school, academic_year=year, component=components[part], section=section,
                    subject=subject, held_on=date(2026, 5, 4), status=Exam.Status.MARKS_UPLOADED,
                )
                for e in earlier:
                    # Roll 2 carries a backlog in the first subject; roll 3 is
                    # missing one paper of the second.
                    if e.roll_number == 3 and index == 1 and part == "external":
                        continue
                    percent = rng.randint(48, 92)
                    if e.roll_number == 2 and index == 0:
                        percent = rng.randint(12, 24)
                    marks.append(
                        MarkEntry(
                            school=school, exam=exam, enrolment=e, uploaded_by=teacher,
                            marks_obtained=Decimal(round(exam.component.max_marks * percent / 100)),
                        )
                    )
    MarkEntry.objects.bulk_create(marks, batch_size=1000)
    compute_results(term.id)
    # Recent enough that the demo students can still raise a query on it.
    TermResult.objects.filter(school=school, term=term).update(
        status=TermResult.Status.PUBLISHED,
        published_at=timezone.now() - timedelta(days=3),
        published_by=principal,
    )
    return term


def _fees(school, year, enrolments, principal):
    FeeDemand.objects.bulk_create(
        [
            FeeDemand(
                school=school, academic_year=year, enrolment=e, label=label,
                amount_due=Decimal(amount), due_date=due,
            )
            for e in enrolments
            for label, amount, due in (
                ("Semester tuition fee", 42000, date(2026, 8, 15)),
                ("Examination fee", 1800, date(2027, 1, 15)),
            )
        ],
        batch_size=1000,
    )
    # By roll number: a third have paid in full, a third in part, a third nothing.
    for e in enrolments:
        amount = {1: 43800, 2: 20000}.get(e.roll_number % 3)
        if amount:
            apply_payment(
                school, e, Decimal(amount), mode=Payment.Mode.choices[0][0], reference="DEMO",
                user=principal, is_demo=True,
            )


def _png(text):
    image = Image.new("RGB", (640, 240), "white")
    ImageDraw.Draw(image).text((30, 100), text, fill="black")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _answer_sheet():
    with pymupdf.open() as document:
        for number in (1, 2):
            page = document.new_page()
            page.insert_text((72, 90), f"Demo answer sheet (made up) - page {number}", fontsize=14)
            for line in range(8):
                page.insert_text((72, 140 + line * 40), f"Q{line + 1}. Sample answer line.", fontsize=11)
        return document.tobytes()


def _queries(school, term, departments, teachers, enrolments):
    """One query in each status on the first CSE students, and a sheet to view."""
    cell = Teacher.objects.get(school=school, user=teachers["CSE"][0])
    cell.is_exam_cell = True
    cell.save(update_fields=["is_exam_cell", "updated_at"])

    first_section = [
        e for e in enrolments
        if e.section.name == "CSE-A" and e.section.class_level.number == min(
            x.section.class_level.number for x in enrolments
        )
    ]
    first_section.sort(key=lambda e: e.roll_number)
    Status, Kind = ResultQuery.Status, ResultQuery.Kind

    def raise_query(student, kind, category, description, result=None, path=()):
        query = ResultQuery.objects.create(
            school=school, student=student, kind=kind, category=category,
            description=description, subject_result=result,
        )
        services.record(query, "", Status.SUBMITTED, student.user)
        for status, remark in path:
            if status == Status.UNDER_REVIEW:
                query.assigned_teacher = cell
            services.move(query, status, cell.user, remark)
        return query

    def result_of(student, order=1):
        return (
            SubjectResult.objects.filter(school=school, term_result__term=term,
                                         term_result__enrolment__student=student)
            .select_related("term_result__enrolment", "subject")
            .order_by("subject__display_order")[order - 1]
        )

    review = (Status.UNDER_REVIEW, "")
    one, two, three, four = (e.student for e in first_section[:4])
    query = raise_query(
        one, Kind.DISCREPANCY, "totaling_error", "The total looks lower than my answers add up to.",
        result_of(one),
    )
    proof = _png("Demo proof: a made-up photo of a totalled page")
    services.store_proof(
        query,
        SimpleNamespace(data=proof, extension="png", mime="image/png", name="page.png", size=len(proof), pages=1),
    )
    raise_query(two, Kind.DISCREPANCY, "marks_not_entered", "Please check my marks.", result_of(two),
                [review])
    raise_query(three, Kind.DISCREPANCY, "absent_marked", "I did sit this paper.", result_of(three, 2),
                [review, (Status.RESOLVED, "Checked against the attendance sheet.")])
    raise_query(four, Kind.DISCREPANCY, "wrong_subject", "These look like another subject's marks.",
                result_of(four), [(Status.REJECTED, "The subject on the sheet is correct.")])
    raise_query(two, Kind.PROFILE_CORRECTION, "name_spelling", "My surname is misspelt on the portal.")

    result = result_of(one)
    paper = Exam.objects.get(
        school=school, subject=result.subject, section=result.term_result.enrolment.section,
        component__part="external",
    )
    sheet = _answer_sheet()
    copies.store_copy(
        paper, one, SimpleNamespace(data=sheet, extension="pdf", mime="application/pdf", pages=2), cell.user
    )
    query = raise_query(one, Kind.COPY_VIEW, "view_answer_sheet", "I would like to see my answer sheet.",
                        result, [review])
    copies.grant(query, [paper])
    services.move(query, Status.RESOLVED, cell.user, "You can view it for a few days.")
