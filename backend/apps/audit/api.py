"""The principal's view of who did what, read from the audit trail."""

from django.db.models import Q
from django.utils.dateparse import parse_date
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.pagination import DefaultPagination
from apps.api.permissions import CanOverride
from apps.core.tenancy import school_of

from .models import AuditLog


def _marks(value):
    """18.00 reads as 18, and 7.50 as 7.5."""
    return value.rstrip("0").rstrip(".") if "." in value else value


def _details(entry):
    """Mark-by-mark lines. Nothing else from the stored payload is sent out."""
    lines = []
    for change in (entry.after or {}).get("changes", []):
        line = f"{change['student']}: "
        line += _marks(change["new"])
        if change["old"] is not None:
            line = f"{change['student']}: {_marks(change['old'])} → {_marks(change['new'])}"
        if change.get("reason"):
            line += f" ({change['reason']})"
        lines.append(line)
    return lines


def _row(entry):
    actor = entry.actor
    return {
        "id": entry.pk,
        "at": entry.created_at,
        "name": (actor.get_full_name() or actor.username) if actor else None,
        "username": actor.username if actor else None,
        "role": actor.role if actor else None,
        "role_label": actor.get_role_display() if actor else None,
        "action": entry.action,
        "action_label": entry.get_action_display(),
        "summary": entry.summary,
        "details": _details(entry),
    }


class AuditLogView(APIView):
    permission_classes = [CanOverride]

    def get(self, request):
        entries = (
            AuditLog.objects.filter(school=school_of(request))
            .select_related("actor")
            .order_by("-created_at", "-id")
        )
        params = request.query_params
        if params.get("role"):
            entries = entries.filter(actor__role=params["role"])
        if params.get("action"):
            entries = entries.filter(action=params["action"])
        for name, lookup in (("from", "created_at__date__gte"), ("to", "created_at__date__lte")):
            try:
                day = parse_date(params.get(name, ""))
            except ValueError:
                day = None
            if day:
                entries = entries.filter(**{lookup: day})
        for word in params.get("search", "").split():
            entries = entries.filter(
                Q(actor__username__icontains=word)
                | Q(actor__first_name__icontains=word)
                | Q(actor__last_name__icontains=word)
                | Q(summary__icontains=word)
            )

        paginator = DefaultPagination()
        page = paginator.paginate_queryset(entries, request, view=self)
        response = paginator.get_paginated_response([_row(e) for e in page])
        response.data["actions"] = [{"value": a.value, "label": a.label} for a in AuditLog.Action]
        return response
