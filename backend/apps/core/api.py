"""The settings registry over HTTP, for platform superusers only."""

from django.db import transaction
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog

from .college import current_college
from .models import SchoolSetting
from .settings_registry import REGISTRY, InvalidSetting, load_settings, validate


class IsSuperuser(BasePermission):
    message = "Only a superuser can change settings."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superuser)


def _payload(school):
    values = load_settings(school)
    return {
        "settings": [
            {
                "key": key,
                "value": values[key],
                "type": spec.type,
                "min": spec.min,
                "max": spec.max,
                "group": spec.group,
                "choices": list(spec.choices),
            }
            for key, spec in REGISTRY.items()
        ]
    }


class SettingsView(APIView):
    permission_classes = [IsSuperuser]

    def get(self, request):
        return Response(_payload(current_college()))

    def patch(self, request):
        school = current_college()
        if school is None:
            raise ValidationError({"detail": "Create the college first."})
        if not isinstance(request.data, dict) or not request.data:
            raise ValidationError({"detail": 'Send an object such as {"analysis.daily_cap": 5}.'})

        cleaned, errors = {}, {}
        for key, value in request.data.items():
            try:
                cleaned[key] = validate(key, value)
            except InvalidSetting as exc:
                errors[key] = [str(exc)]
        if errors:
            raise ValidationError(errors)

        current = load_settings(school)
        with transaction.atomic():
            for key, value in cleaned.items():
                if current[key] == value:
                    continue
                SchoolSetting.objects.update_or_create(
                    school=school, key=key, defaults={"value": value, "updated_by": request.user}
                )
                AuditLog.objects.create(
                    school=school,
                    actor=request.user,
                    action=AuditLog.Action.SETTING_CHANGED,
                    summary=f"Setting {key} changed",
                    target_model="core.SchoolSetting",
                    target_id=key,
                    before={key: current[key]},
                    after={key: value},
                )
        return Response(_payload(school))
