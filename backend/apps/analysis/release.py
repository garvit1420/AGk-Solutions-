"""Showing reviewed feedback to students."""

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.audit.models import AuditLog

from .models import AnalysisBatch, StudentWeakness, StudyAnalysis
from .pipeline import norm


@transaction.atomic
def release(analyses, teacher):
    """Releases those that are finished and unreleased; returns how many.

    A copy-checking run has marks and no feedback, so it is never released.

    The student's long-term weak topics are updated here, not when the model
    answers, so nothing a teacher has not seen is remembered.
    """
    now = timezone.now()
    count = 0
    for analysis in analyses:
        if analysis.batch and analysis.batch.kind == AnalysisBatch.Kind.MARKING:
            continue
        changed = StudyAnalysis.objects.filter(pk=analysis.pk, status=StudyAnalysis.Status.DONE).update(
            status=StudyAnalysis.Status.RELEASED, released_at=now, released_by_teacher=teacher,
            updated_at=now,
        )
        if not changed:
            continue
        count += 1
        _remember(analysis, now)
        AuditLog.objects.create(
            school_id=analysis.school_id,
            actor=teacher.user,
            action=AuditLog.Action.ANALYSIS_RELEASED,
            summary=f"Feedback {analysis.pk} released",
            target_model="analysis.StudyAnalysis",
            target_id=str(analysis.pk),
            after={"student_id": analysis.student_id, "subject_id": analysis.subject_id},
        )
    return count


def _remember(analysis, now):
    analysis.refresh_from_db()
    known = {
        norm(w.topic): w
        for w in StudentWeakness.objects.filter(
            student_id=analysis.student_id, subject_id=analysis.subject_id
        )
    }
    topics = {norm(a["topic"]): a["topic"].strip()[:120] for a in analysis.result_json["improvement_areas"]}
    for key, name in topics.items():
        if key in known:
            StudentWeakness.objects.filter(pk=known[key].pk).update(
                times_seen=F("times_seen") + 1, last_seen_at=now, updated_at=now
            )
        else:
            StudentWeakness.objects.create(
                school_id=analysis.school_id, student_id=analysis.student_id,
                subject_id=analysis.subject_id, topic=name, last_seen_at=now,
            )
