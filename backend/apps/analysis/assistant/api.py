"""The student's study assistant. No student id is ever taken from the request."""

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsStudent
from apps.core.settings_registry import load_settings
from apps.schools.models import Student

from ..llm import provider as providers
from ..models import StudyChatMessage
from .chat import HISTORY, answer

RECENT = 50
Role = StudyChatMessage.Role


class DailyLimitReached(APIException):
    status_code = 429
    default_detail = "You have used today's messages. Try again tomorrow."


class ChatSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=1000)


def _mine(student):
    return StudyChatMessage.objects.filter(school=student.school_id, student=student)


def _today():
    return timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)


def _status(student):
    config = load_settings(student.school)
    limit = config["ai.student_chat_daily_limit"]
    used = _mine(student).filter(role=Role.USER, created_at__gte=_today()).count()
    return {
        "limit": limit,
        "remaining": max(limit - used, 0),
        "ai_active": providers.unavailable_reason(config) is None,
    }


def _row(message):
    return {
        "id": message.pk,
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at,
    }


def _recent(student, count):
    newest = _mine(student).filter(cleared=False).order_by("-created_at", "-id")[:count]
    return list(reversed(newest))


class MessagesView(APIView):
    permission_classes = [IsStudent]
    student_may_write = True

    def get(self, request):
        rows = _recent(request.student, RECENT)
        return Response({"results": [_row(m) for m in rows], **_status(request.student)})

    def delete(self, request):
        mine = _mine(request.student)
        mine.filter(created_at__lt=_today()).delete()
        mine.update(content="", cleared=True, updated_at=timezone.now())
        return Response(status=204)


class ChatView(APIView):
    """Routed outside the request transaction, see ``apps.api.urls``."""

    permission_classes = [IsStudent]
    student_may_write = True

    def post(self, request):
        serializer = ChatSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        text = serializer.validated_data["message"]
        student = request.student

        def save(role, content):
            return StudyChatMessage.objects.create(
                school_id=student.school_id, student=student, role=role, content=content
            )

        # The question is counted before the model is asked, so parallel requests
        # cannot slip past the limit.
        with transaction.atomic():
            Student.objects.select_for_update().get(pk=student.pk)
            if _status(student)["remaining"] <= 0:
                raise DailyLimitReached()
            history = _recent(student, HISTORY)
            question = save(Role.USER, text)

        reply = save(Role.ASSISTANT, answer(student, text, history))
        return Response(
            {"question": _row(question), "reply": _row(reply), **_status(student)}, status=201
        )
