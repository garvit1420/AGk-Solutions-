"""School setup: the session, subjects, exam structure and the exam papers.

Uploading students gives a school its classes and sections. Marks can only be
entered against an ``Exam`` (one paper of one subject for one section), so
before any teacher can work the school needs four things, in this order:

1. a current academic year,
2. subjects for each class,
3. an exam structure (terms, and the components such as "Half Yearly, 80 marks"),
4. the papers themselves, which this module creates for every section.

Every step is safe to repeat: papers and subjects that already exist are
skipped, never duplicated or overwritten.
"""

import re
from collections import defaultdict
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils.text import slugify

from apps.core.settings_registry import get_setting
from apps.audit.models import AuditLog
from apps.exams.models import Exam
from apps.schools.models import AcademicYear, ClassLevel, Section

from .models import (
    AssessmentComponent,
    ExamScheme,
    GradeBand,
    GradeScale,
    Subject,
    Term,
)

MAX_SUBJECTS_PER_RUN = 30
MAX_TERMS = 4
MAX_COMPONENTS = 6

# The CBSE-style nine-point scale, used when a school has no grading yet.


class SetupError(Exception):
    """A refusal the API reports as ``{"detail": message}`` with ``status``."""

    status = 400


class Conflict(SetupError):
    status = 409


class NotFound(SetupError):
    status = 404


def current_year(school):
    return AcademicYear.objects.filter(school=school, is_current=True).first()


def _require_year(school):
    year = current_year(school)
    if year is None:
        raise Conflict("Set the current academic year first (step 1).")
    return year


def _audit(school, user, summary, after=None):
    AuditLog.objects.create(
        school=school,
        actor=user,
        action=AuditLog.Action.SCHOOL_SETUP,
        summary=summary,
        target_model="academics.setup",
        after=after or {},
    )


# --- what exists, and what is missing -----------------------------------------


def _load(school, year):
    sections = defaultdict(list)
    for section in Section.objects.filter(school=school):
        sections[section.class_level_id].append(section)
    subjects = defaultdict(list)
    for subject in Subject.objects.filter(
        school=school, is_active=True, kind=Subject.Kind.SCHOLASTIC
    ).order_by("display_order", "name"):
        subjects[subject.class_level_id].append(subject)
    existing = set(
        Exam.objects.filter(school=school, academic_year=year).values_list(
            "component_id", "section_id", "subject_id"
        )
    )
    schemes = list(
        ExamScheme.objects.filter(school=school, academic_year=year, is_active=True)
        .prefetch_related("class_levels", "terms__components")
        .order_by("name")
    )
    return sections, subjects, existing, schemes


def _term_papers(scheme, term, sections, subjects):
    """Every (component, section, subject) a term should have a paper for."""
    level_ids = sorted(level.id for level in scheme.class_levels.all())
    return [
        (component, section, subject)
        for component in term.components.all()
        for level_id in level_ids
        for section in sections[level_id]
        for subject in subjects[level_id]
    ]


def status(school):
    year = current_year(school)
    levels = list(ClassLevel.objects.filter(school=school))
    sections_by_level = defaultdict(int)
    for level_id in Section.objects.filter(school=school).values_list("class_level_id", flat=True):
        sections_by_level[level_id] += 1
    subjects_by_level = defaultdict(int)
    for level_id in Subject.objects.filter(school=school, is_active=True).values_list(
        "class_level_id", flat=True
    ):
        subjects_by_level[level_id] += 1

    schemes_out, covered = [], {}
    papers_missing_total = 0
    if year is not None:
        sections, subjects, existing, schemes = _load(school, year)
        for scheme in schemes:
            level_ids = [level.id for level in scheme.class_levels.all()]
            for level_id in level_ids:
                covered[level_id] = scheme.name
            terms_out = []
            for term in scheme.terms.all():
                wanted = _term_papers(scheme, term, sections, subjects)
                missing = sum(1 for c, sec, sub in wanted if (c.id, sec.id, sub.id) not in existing)
                papers_missing_total += missing
                terms_out.append(
                    {
                        "id": term.id,
                        "name": term.name,
                        "weight_percent": str(term.weight_percent),
                        "components": [
                            {"name": c.name, "max_marks": str(c.max_marks), "part": c.part}
                            for c in term.components.all()
                        ],
                        "papers_total": len(wanted),
                        "papers_missing": missing,
                    }
                )
            schemes_out.append(
                {
                    "id": scheme.id,
                    "name": scheme.name,
                    "classes": [str(level) for level in sorted(scheme.class_levels.all(), key=lambda x: x.number)],
                    "terms": terms_out,
                }
            )

    return {
        "year": {"id": year.id, "name": year.name} if year else None,
        "classes": [
            {
                "id": level.id,
                "number": level.number,
                "name": str(level),
                "sections": sections_by_level[level.id],
                "subjects": subjects_by_level[level.id],
                "scheme": covered.get(level.id),
            }
            for level in levels
        ],
        "schemes": schemes_out,
        "papers_missing": papers_missing_total,
    }


# --- step 1: the session -------------------------------------------------------


def create_year(school, user, start, end):
    if current_year(school) is not None:
        raise Conflict("This college already has a current academic year.")
    days = (end - start).days
    if not 200 <= days <= 500:
        raise SetupError("An academic year should run for about a year. Check the two dates.")
    name = f"{start.year}-{end.year % 100:02d}" if end.year != start.year else str(start.year)
    if AcademicYear.objects.filter(school=school, name=name).exists():
        raise Conflict(f"An academic year called {name} already exists. Ask the administrator to make it current.")
    with transaction.atomic():
        year = AcademicYear.objects.create(
            school=school, name=name, start_date=start, end_date=end, is_current=True
        )
        _audit(school, user, f"Created academic year {name}", {"year": year.pk})
    return year


# --- step 2: subjects ----------------------------------------------------------


def _clean_names(names):
    seen, cleaned = set(), []
    for raw in names:
        name = re.sub(r"\s+", " ", str(raw)).strip().lstrip("=+-@")
        if not name:
            continue
        if len(name) > 100:
            raise SetupError(f'"{name[:30]}…" is too long for a subject name.')
        if name.lower() not in seen:
            seen.add(name.lower())
            cleaned.append(name)
    if not cleaned:
        raise SetupError("Type at least one subject name.")
    if len(cleaned) > MAX_SUBJECTS_PER_RUN:
        raise SetupError(f"Add at most {MAX_SUBJECTS_PER_RUN} subjects at a time.")
    return cleaned


def _subject_code(name, taken):
    base = re.sub(r"[^A-Z0-9]", "", slugify(name).upper())[:10] or "SUBJ"
    code, n = base, 2
    while code in taken:
        code = f"{base[:17]}{n}"
        n += 1
    taken.add(code)
    return code


def add_subjects(school, user, level_ids, names):
    names = _clean_names(names)
    levels = list(ClassLevel.objects.filter(school=school, pk__in=set(level_ids)).order_by("number"))
    if not levels or len(levels) != len(set(level_ids)):
        raise NotFound("One of the chosen semesters does not exist.")

    created = skipped = 0
    with transaction.atomic():
        for level in levels:
            have = list(Subject.objects.filter(school=school, class_level=level))
            have_names = {s.name.lower() for s in have}
            taken_codes = {s.code for s in have}
            order = max((s.display_order for s in have), default=0)
            new = []
            for name in names:
                if name.lower() in have_names:
                    skipped += 1
                    continue
                order += 1
                new.append(
                    Subject(
                        school=school,
                        class_level=level,
                        name=name,
                        code=_subject_code(name, taken_codes),
                        display_order=order,
                    )
                )
            Subject.objects.bulk_create(new)
            created += len(new)
        _audit(
            school,
            user,
            f"Added {created} subjects to {len(levels)} semesters",
            {"classes": [level.number for level in levels], "subjects": names},
        )
    return {"created": created, "skipped": skipped}


# --- step 3: exam structure ----------------------------------------------------


def _scale_from_settings(school):
    """A grade scale from the college's ``result.grade_bands`` setting. Passing
    grades get grade points counting down from 10; grades below the pass mark 0."""
    bands = sorted(get_setting(school, "result.grade_bands"), key=lambda band: -band[1])
    passing = get_setting(school, "result.passing_percentage")
    scale = GradeScale.objects.create(school=school, name="Default grade scale", is_default=True)
    highest = 100
    rows = []
    for position, (grade, lowest) in enumerate(bands):
        passes = lowest >= passing
        rows.append(
            GradeBand(
                school=school, grade_scale=scale, grade=grade, min_percent=lowest, max_percent=highest,
                is_pass=passes, grade_point=max(10 - position, 1) if passes else 0,
            )
        )
        highest = max(lowest - 1, 0)
    GradeBand.objects.bulk_create(rows)
    return scale


def _default_grade_scale(school):
    scale = (
        GradeScale.objects.filter(school=school, is_default=True).first()
        or GradeScale.objects.filter(school=school).first()
    )
    if scale is None:
        scale = _scale_from_settings(school)
    return scale


def create_scheme(school, user, name, level_ids, terms, passing_percent):
    """``terms`` is ``[{"name", "weight_percent", "components": [{"name", "max_marks"}]}]``."""
    year = _require_year(school)
    levels = list(ClassLevel.objects.filter(school=school, pk__in=set(level_ids)).order_by("number"))
    if not levels or len(levels) != len(set(level_ids)):
        raise NotFound("One of the chosen semesters does not exist.")
    if not 1 <= len(terms) <= MAX_TERMS:
        raise SetupError(f"Use between 1 and {MAX_TERMS} terms.")
    names = [t["name"].strip().lower() for t in terms]
    if len(set(names)) != len(names):
        raise SetupError("Two terms have the same name.")
    total = sum((t["weight_percent"] for t in terms), Decimal("0"))
    if total != Decimal("100"):
        raise SetupError(f"The terms must add up to 100%. They add up to {total}%.")
    for term in terms:
        if not 1 <= len(term["components"]) <= MAX_COMPONENTS:
            raise SetupError(f"{term['name']}: use between 1 and {MAX_COMPONENTS} exams.")
        comp_names = [c["name"].strip().lower() for c in term["components"]]
        if len(set(comp_names)) != len(comp_names):
            raise SetupError(f"{term['name']}: two exams have the same name.")

    already = {}
    for scheme in ExamScheme.objects.filter(school=school, academic_year=year).prefetch_related("class_levels"):
        for level in scheme.class_levels.all():
            already[level.id] = scheme.name
    for level in levels:
        if level.id in already:
            raise Conflict(f"{level} already has the exam structure \"{already[level.id]}\".")

    scheme_name = (name or "").strip() or f"{school.name} {year.name}"
    try:
        with transaction.atomic():
            scheme = ExamScheme.objects.create(
                school=school,
                name=scheme_name,
                academic_year=year,
                grade_scale=_default_grade_scale(school),
                passing_percent=passing_percent,
            )
            scheme.class_levels.set(levels)
            for t_index, t in enumerate(terms, start=1):
                term = Term.objects.create(
                    school=school,
                    exam_scheme=scheme,
                    name=t["name"].strip(),
                    sequence=t_index,
                    weight_percent=t["weight_percent"],
                )
                AssessmentComponent.objects.bulk_create(
                    AssessmentComponent(
                        school=school,
                        term=term,
                        name=c["name"].strip(),
                        code=f"T{t_index}E{c_index}",
                        # bulk_create skips save(), so the part is settled here.
                        part=c.get("part")
                        or AssessmentComponent.guess_part(c["name"], f"T{t_index}E{c_index}", False),
                        max_marks=c["max_marks"],
                        sequence=c_index,
                    )
                    for c_index, c in enumerate(t["components"], start=1)
                )
            _audit(
                school,
                user,
                f"Created exam structure \"{scheme_name}\" for {len(levels)} semesters",
                {"scheme": scheme.pk, "classes": [level.number for level in levels]},
            )
    except IntegrityError:
        raise Conflict(f"An exam structure called \"{scheme_name}\" already exists.") from None
    return scheme


# --- step 4: the papers --------------------------------------------------------


def create_papers(school, user, term_id=None):
    """Creates every missing paper, for one term or all terms of the current year."""
    year = _require_year(school)
    sections, subjects, existing, schemes = _load(school, year)
    if term_id is not None and not any(t.pk == term_id for s in schemes for t in s.terms.all()):
        raise NotFound("That term does not exist.")

    new, already, warnings = [], 0, []
    for scheme in schemes:
        for level in scheme.class_levels.all():
            if not sections[level.id]:
                warnings.append(f"{level} has no sections yet. Upload its students first.")
            elif not subjects[level.id]:
                warnings.append(f"{level} has no subjects yet, so it got no papers (step 2).")
        for term in scheme.terms.all():
            if term_id is not None and term.pk != term_id:
                continue
            for component, section, subject in _term_papers(scheme, term, sections, subjects):
                if (component.id, section.id, subject.id) in existing:
                    already += 1
                else:
                    new.append(
                        Exam(
                            school=school,
                            academic_year=year,
                            component=component,
                            section=section,
                            subject=subject,
                        )
                    )
    with transaction.atomic():
        Exam.objects.bulk_create(new, batch_size=500, ignore_conflicts=True)
        if new:
            _audit(school, user, f"Created {len(new)} exam papers", {"created": len(new)})
    return {"created": len(new), "already_there": already, "warnings": sorted(set(warnings))}
