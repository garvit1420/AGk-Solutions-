"""Non-destructive sync from an uploaded studio DataSource back to ERP models.

Supports two targets:
- ``students``: updates matched Student / active Enrolment fields by Admission No.
- ``subject_marks``: updates or creates SubjectResult rows for a chosen Term by
  Admission No + Subject, and recalculates affected TermResult totals.

Nothing is ever deleted or truncated, blank spreadsheet cells never erase
existing ERP values, and teacher section visibility (``own_class_only``) is
enforced on every matched student.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.academics.models import Subject, Term
from apps.reports.models import SubjectResult, TermResult
from apps.schools.models import Enrolment, Student
from apps.schools.visibility import own_class_only

from . import services
from .models import DataSource


class SyncError(Exception):
    """Raised when sync inputs are invalid or incomplete."""


def _clean_str(val):
    if val is None:
        return ""
    return str(val).strip()


def _parse_date(val):
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    s = _clean_str(val)
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(val):
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val).strip())
    except (InvalidOperation, ValueError):
        return None


def _parse_int(val):
    d = _parse_decimal(val)
    if d is None:
        return None
    try:
        return int(d)
    except (ValueError, OverflowError):
        return None


def _normalize_gender(val):
    s = _clean_str(val).lower()
    if s in ("m", "male", "boy"):
        return Student.Gender.MALE
    if s in ("f", "female", "girl"):
        return Student.Gender.FEMALE
    if s in ("o", "other"):
        return Student.Gender.OTHER
    return None


def _grade_for_percent(pct, bands):
    for band in bands or []:
        low = band.get("min")
        high = band.get("max")
        if low is not None and pct >= float(low) and (high is None or pct <= float(high)):
            return str(band.get("grade") or "")
    return ""


def _allowed_enrolments(school, user):
    allowed = own_class_only(school, user)
    qs = Enrolment.objects.filter(
        school=school, academic_year__is_current=True, status=Enrolment.Status.ACTIVE
    ).select_related("student", "section__class_level", "academic_year")
    if allowed is not None:
        qs = qs.filter(section_id__in=allowed)
    return {e.student.admission_number.strip().upper(): e for e in qs if e.student.admission_number}


def _sync_students(project, user, records, mapping, dry_run):
    adm_col = mapping.get("admission_no")
    if not adm_col:
        raise SyncError("Map the Admission No column to match existing students.")

    by_adm = _allowed_enrolments(project.school, user)
    updated = 0
    unchanged = 0
    skipped = 0
    changes = []
    warnings = []
    seen = set()

    for idx, rec in enumerate(records, start=1):
        adm = _clean_str(rec.get(adm_col)).upper()
        if not adm:
            skipped += 1
            if len(warnings) < 10:
                warnings.append(f"Row {idx}: missing Admission No.")
            continue
        if adm in seen:
            continue
        seen.add(adm)

        enrolment = by_adm.get(adm)
        if not enrolment:
            skipped += 1
            if len(warnings) < 10:
                warnings.append(f"Row {idx} ({adm}): no matching active student in your scope.")
            continue

        student = enrolment.student
        student_updates = []
        enrolment_updates = []

        text_fields = [
            ("first_name", "First name", 80),
            ("last_name", "Last name", 80),
            ("guardian_name", "Guardian name", 160),
            ("guardian_phone", "Guardian phone", 32),
            ("guardian_email", "Guardian email", 254),
        ]
        for key, label, max_len in text_fields:
            col = mapping.get(key)
            if not col:
                continue
            new_val = _clean_str(rec.get(col))[:max_len]
            if not new_val:
                continue  # Non-destructive: blank cell never erases existing ERP value
            old_val = getattr(student, key) or ""
            if new_val != old_val:
                setattr(student, key, new_val)
                student_updates.append(key)
                if len(changes) < 15:
                    changes.append({"id": adm, "field": label, "before": old_val or "—", "after": new_val})

        if mapping.get("date_of_birth"):
            dob = _parse_date(rec.get(mapping["date_of_birth"]))
            if dob and dob != student.date_of_birth:
                if len(changes) < 15:
                    changes.append({
                        "id": adm,
                        "field": "Date of birth",
                        "before": student.date_of_birth.isoformat() if student.date_of_birth else "—",
                        "after": dob.isoformat(),
                    })
                student.date_of_birth = dob
                student_updates.append("date_of_birth")

        if mapping.get("gender"):
            gender = _normalize_gender(rec.get(mapping["gender"]))
            if gender and gender != student.gender:
                if len(changes) < 15:
                    changes.append({"id": adm, "field": "Gender", "before": student.gender or "—", "after": gender})
                student.gender = gender
                student_updates.append("gender")

        if mapping.get("roll_number"):
            roll = _parse_int(rec.get(mapping["roll_number"]))
            if roll is not None and roll > 0 and roll != enrolment.roll_number:
                if len(changes) < 15:
                    changes.append({
                        "id": adm,
                        "field": "Roll No",
                        "before": str(enrolment.roll_number),
                        "after": str(roll),
                    })
                enrolment.roll_number = roll
                enrolment_updates.append("roll_number")

        if student_updates or enrolment_updates:
            updated += 1
            if not dry_run:
                if student_updates:
                    student.save(update_fields=[*student_updates, "updated_at"])
                if enrolment_updates:
                    enrolment.save(update_fields=[*enrolment_updates, "updated_at"])
        else:
            unchanged += 1

    return {
        "updated": updated,
        "created": 0,
        "unchanged": unchanged,
        "skipped": skipped,
        "changes": changes,
        "warnings": warnings,
    }


def _recompute_term_result(tr, pass_percent, bands):
    rows = list(tr.subject_results.all())
    if not rows:
        return
    total_obt = sum((r.marks_obtained for r in rows), Decimal("0"))
    total_max = sum((r.marks_max for r in rows), Decimal("0"))
    pct = (total_obt / total_max * Decimal("100")).quantize(Decimal("0.01")) if total_max > 0 else Decimal("0.00")
    failed = sum(1 for r in rows if not r.is_pass)
    tr.total_obtained = total_obt
    tr.total_max = total_max
    tr.percent = pct
    tr.subjects_failed = failed
    if not tr.grade and bands:
        tr.grade = _grade_for_percent(float(pct), bands)
    tr.save(update_fields=["total_obtained", "total_max", "percent", "subjects_failed", "grade", "updated_at"])


def _sync_subject_marks(project, user, records, mapping, term_id, dry_run):
    adm_col = mapping.get("admission_no")
    subj_col = mapping.get("subject")
    marks_col = mapping.get("marks_obtained")
    if not adm_col or not subj_col or not marks_col:
        raise SyncError("Map Admission No, Subject, and Marks Obtained columns.")

    try:
        term = Term.objects.select_related("exam_scheme__academic_year").get(school=project.school, pk=term_id)
    except (Term.DoesNotExist, ValueError, TypeError):
        raise SyncError("Choose a valid term for subject marks.") from None

    by_adm = _allowed_enrolments(project.school, user)
    subjects = {}
    for subj in Subject.objects.filter(school=project.school):
        subjects[subj.name.strip().lower()] = subj
        if subj.code:
            subjects[subj.code.strip().lower()] = subj

    pass_pct = float(services.school_pass_percent(project.school))
    bands = services.school_grade_bands(project.school)

    updated = 0
    created = 0
    unchanged = 0
    skipped = 0
    changes = []
    warnings = []
    touched_term_results = {}

    for idx, rec in enumerate(records, start=1):
        adm = _clean_str(rec.get(adm_col)).upper()
        subj_name = _clean_str(rec.get(subj_col))
        raw_marks = rec.get(marks_col)
        if not adm or not subj_name:
            skipped += 1
            if len(warnings) < 10:
                warnings.append(f"Row {idx}: missing Admission No or Subject.")
            continue

        enrolment = by_adm.get(adm)
        if not enrolment:
            skipped += 1
            if len(warnings) < 10:
                warnings.append(f"Row {idx} ({adm}): no matching active student in your scope.")
            continue

        subject = subjects.get(subj_name.lower())
        if not subject:
            skipped += 1
            if len(warnings) < 10:
                warnings.append(f"Row {idx} ({adm} · {subj_name}): unknown subject in ERP.")
            continue

        is_absent = _clean_str(raw_marks).upper() == "AB"
        marks_val = Decimal("0") if is_absent else _parse_decimal(raw_marks)
        if marks_val is None or marks_val < 0:
            skipped += 1
            if len(warnings) < 10:
                warnings.append(f"Row {idx} ({adm} · {subj_name}): invalid marks value.")
            continue

        max_val = _parse_decimal(rec.get(mapping["marks_max"])) if mapping.get("marks_max") else None
        grade_val = _clean_str(rec.get(mapping["grade"]))[:8] if mapping.get("grade") else ""

        tr = TermResult.objects.filter(school=project.school, enrolment=enrolment, term=term).first()
        sr = SubjectResult.objects.filter(term_result=tr, subject=subject).first() if tr else None

        effective_max = max_val if (max_val and max_val > 0) else (sr.marks_max if sr else Decimal("100"))
        if marks_val > effective_max:
            skipped += 1
            if len(warnings) < 10:
                warnings.append(f"Row {idx} ({adm} · {subj_name}): marks ({marks_val}) exceed max ({effective_max}).")
            continue

        pct = (marks_val / effective_max * Decimal("100")).quantize(Decimal("0.01")) if effective_max > 0 else Decimal("0.00")
        effective_grade = grade_val or _grade_for_percent(float(pct), bands)
        is_pass = (not is_absent) and float(pct) >= pass_pct

        if sr is None:
            created += 1
            if len(changes) < 15:
                changes.append({
                    "id": f"{adm} · {subject.name}",
                    "field": "Marks (new)",
                    "before": "—",
                    "after": f"{'AB' if is_absent else marks_val} ({effective_grade or '—'})",
                })
            if not dry_run:
                if tr is None:
                    tr = TermResult.objects.create(
                        school=project.school,
                        academic_year=enrolment.academic_year,
                        enrolment=enrolment,
                        term=term,
                        total_obtained=Decimal("0"),
                        total_max=Decimal("0"),
                        percent=Decimal("0"),
                        status=TermResult.Status.DRAFT,
                    )
                SubjectResult.objects.create(
                    school=project.school,
                    term_result=tr,
                    subject=subject,
                    marks_obtained=marks_val,
                    marks_max=effective_max,
                    percent=pct,
                    grade=effective_grade,
                    is_pass=is_pass,
                    was_absent=is_absent,
                )
                touched_term_results[tr.id] = tr
        else:
            changed = (
                sr.marks_obtained != marks_val
                or sr.marks_max != effective_max
                or sr.was_absent != is_absent
                or (grade_val and sr.grade != grade_val)
            )
            if changed:
                updated += 1
                if len(changes) < 15:
                    changes.append({
                        "id": f"{adm} · {subject.name}",
                        "field": "Marks",
                        "before": f"{'AB' if sr.was_absent else sr.marks_obtained} ({sr.grade or '—'})",
                        "after": f"{'AB' if is_absent else marks_val} ({effective_grade or '—'})",
                    })
                if not dry_run:
                    sr.marks_obtained = marks_val
                    sr.marks_max = effective_max
                    sr.percent = pct
                    sr.grade = effective_grade
                    sr.is_pass = is_pass
                    sr.was_absent = is_absent
                    sr.save(update_fields=["marks_obtained", "marks_max", "percent", "grade", "is_pass", "was_absent", "updated_at"])
                    touched_term_results[tr.id] = tr
            else:
                unchanged += 1

    if not dry_run:
        for tr in touched_term_results.values():
            _recompute_term_result(tr, pass_pct, bands)

    return {
        "updated": updated,
        "created": created,
        "unchanged": unchanged,
        "skipped": skipped,
        "changes": changes,
        "warnings": warnings,
    }


def sync_source_to_erp(project, user, source, target, mapping, term_id=None, dry_run=True):
    """Preview or apply a non-destructive sync from ``source`` into ERP models."""
    if source.kind not in (DataSource.Kind.SPREADSHEET, DataSource.Kind.DOCUMENT):
        raise SyncError("Only uploaded spreadsheets or PDF tables can be synced to ERP.")
    if source.status != DataSource.Status.READY:
        raise SyncError("This source is not ready yet.")
    if target not in ("students", "subject_marks"):
        raise SyncError("Choose either Student details or Subject-wise marks.")

    records = source.records or []
    mapping = mapping or {}

    with transaction.atomic():
        if target == "students":
            result = _sync_students(project, user, records, mapping, dry_run)
        else:
            result = _sync_subject_marks(project, user, records, mapping, term_id, dry_run)

        refreshed = []
        if not dry_run and (result["updated"] > 0 or result["created"] > 0):
            for school_src in project.sources.filter(kind=DataSource.Kind.SCHOOL):
                opts = school_src.options or {}
                if opts.get("dataset"):
                    try:
                        services.ingest_school(project, user, opts["dataset"], opts.get("params") or {}, source=school_src)
                        refreshed.append(school_src.name)
                    except Exception:
                        pass

    return {"dry_run": dry_run, "target": target, "refreshed_sources": refreshed, **result}
