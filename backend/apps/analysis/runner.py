"""Running analyses in the background, and tidying up after a restart."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.conf import settings
from django.core.signals import request_started
from django.db import close_old_connections, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=10)
_executor = None


def _pool():
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="analysis")
    return _executor


def _work(analysis_id):
    from .pipeline import run_analysis

    close_old_connections()
    try:
        run_analysis(analysis_id)
    except Exception:
        logger.exception("Analysis worker failed for %s", analysis_id)
    finally:
        close_old_connections()


def start(analysis_id):
    """``sync`` runs now; ``thread`` runs after the request's transaction commits."""
    if settings.ANALYSIS_MODE == "sync":
        from .pipeline import run_analysis

        run_analysis(analysis_id)
    else:
        transaction.on_commit(lambda: _pool().submit(_work, analysis_id))


def fail_stale_runs():
    """Marks runs that a stopped server left behind as failed."""
    from . import files
    from .pipeline import refresh_batch
    from .models import StudyAnalysis, StudyUpload

    cutoff = timezone.now() - STALE_AFTER
    stale = list(
        StudyAnalysis.objects.filter(
            status__in=[StudyAnalysis.Status.RUNNING, StudyAnalysis.Status.QUEUED],
            updated_at__lt=cutoff,
        ).values_list("pk", flat=True)
    )
    if not stale:
        return 0
    StudyAnalysis.objects.filter(pk__in=stale).update(
        status=StudyAnalysis.Status.FAILED,
        error="The server restarted before this analysis finished. Please try again.",
        finished_at=timezone.now(),
    )
    files.delete_files(StudyUpload.objects.filter(analysis_id__in=stale))
    for batch_id in set(StudyAnalysis.objects.filter(pk__in=stale).values_list("batch_id", flat=True)):
        refresh_batch(batch_id)
    return len(stale)


def _cleanup_once(**kwargs):
    # Django discourages database queries in AppConfig.ready(), so do this on
    # the first request the process serves.
    request_started.disconnect(dispatch_uid="analysis-stale-cleanup")
    try:
        fail_stale_runs()
    except Exception:
        logger.exception("Could not tidy up unfinished analyses")


def register_startup_cleanup():
    request_started.connect(_cleanup_once, dispatch_uid="analysis-stale-cleanup", weak=False)
