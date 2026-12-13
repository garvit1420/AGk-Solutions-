"""Authentication endpoints for the React client.

Flow used by the frontend:

1. ``GET  /api/auth/session/``  sets the CSRF cookie and reports who is logged
   in, so a refreshed page can restore its session.
2. ``POST /api/auth/login/``   signs in and starts a session.
3. ``POST /api/auth/logout/``  ends it.

No token is ever returned to JavaScript. The session lives in an HttpOnly
cookie that page scripts cannot read.
"""

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.constants import Role
from apps.accounts.permissions import teacher_of
from apps.accounts import lockout
from apps.accounts.constants import Role
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.core.college import current_college
from apps.core.models import SchoolSetting
from apps.core.settings_registry import load_settings
from apps.core.tenancy import school_of
from apps.schools.models import Section


def _client_ip(request):
    # X-Forwarded-For is deliberately ignored: any client can set it, so
    # trusting it would let an attacker write a fake IP into the audit log.
    # Behind a reverse proxy, configure the proxy to set REMOTE_ADDR instead.
    return request.META.get("REMOTE_ADDR")


def _college_name(school):
    """The UI label: the college.display_name setting when one is saved."""
    saved = SchoolSetting.objects.filter(school=school, key="college.display_name")
    return saved.values_list("value", flat=True).first() or school.name


def _serialise_user(user, school):
    config = load_settings(school)
    return {
        "id": user.pk,
        "username": user.username,
        "full_name": user.get_full_name(),
        "role": user.role,
        "role_label": user.get_role_display(),
        "must_change_password": user.must_change_password,
        "is_superuser": user.is_superuser,
        "features": {"fees": config["feature.fees"], "attendance": config["feature.attendance"]},
        "is_exam_cell": bool((teacher := teacher_of(user)) and teacher.is_exam_cell),
        "class_sections": [
            {"id": s.pk, "label": str(s)}
            for s in Section.objects.filter(school=school, class_teacher=user)
            .select_related("class_level")
            .order_by("class_level__number", "name")
        ]
        if school and user.role == Role.CLASS_TEACHER
        else [],
        "school": (
            {
                "id": school.pk,
                "name": _college_name(school),
                "code": school.code,
                "board": school.board,
            }
            if school
            else None
        ),
    }


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, trim_whitespace=True)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


@method_decorator(ensure_csrf_cookie, name="get")
class SessionView(APIView):
    """Reports the current session and seeds the CSRF cookie."""

    permission_classes = [AllowAny]

    def get(self, request):
        if not request.user.is_authenticated:
            return Response({"authenticated": False})
        return Response(
            {
                "authenticated": True,
                "user": _serialise_user(request.user, school_of(request)),
            }
        )


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "login"

    def post(self, request):
        # DRF only checks CSRF for requests that are already authenticated, so
        # an anonymous login POST would otherwise go unchecked. That permits
        # login CSRF: a hostile page signs the victim into the attacker's
        # account, and anything the victim then uploads lands there.
        SessionAuthentication().enforce_csrf(request)

        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        username = serializer.validated_data["username"]
        minutes = lockout.locked_minutes(username)
        if minutes:
            return Response(
                {"detail": f"Too many failed attempts. Try again in {minutes} minute(s)."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        user = authenticate(
            request,
            username=username,
            password=serializer.validated_data["password"],
        )

        if user is None:
            target = User.objects.filter(username=username).select_related("school").first()
            lockout.record_failure(username, target.school if target else current_college())
            self._log_failed_attempt(request, username)
            # One message for both a wrong username and a wrong password, so
            # the response cannot be used to discover valid usernames.
            return Response(
                {"detail": "Incorrect username or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.is_superuser and user.school_id is None:
            return Response(
                {"detail": "Your account is not linked to a school."},
                status=status.HTTP_403_FORBIDDEN,
            )

        lockout.clear(username)
        # Django cycles the session key here, which prevents session fixation.
        login(request, user)

        return Response({"authenticated": True, "user": _serialise_user(user, user.school)})

    def _log_failed_attempt(self, request, username):
        """Records the attempt against the school the username belongs to.

        Usernames are namespaced as ``<school-code>.<name>``. An attempt on an
        unknown username has no school to file it under, so nothing is written
        rather than inventing a tenant for it.
        """
        target = User.objects.filter(username=username).select_related("school").first()
        if target is None or target.school_id is None:
            return

        AuditLog.objects.create(
            school=target.school,
            actor=None,
            action=AuditLog.Action.LOGIN_FAILED,
            summary=f"Failed login for {username}",
            target_model="accounts.User",
            target_id=str(target.pk),
            ip_address=_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", "")[:300],
        )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response({"authenticated": False})

class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(max_length=128, trim_whitespace=False)
    new_password = serializers.CharField(max_length=128, trim_whitespace=False)


class ChangePasswordView(APIView):
    """Lets a user replace their password. Required of a new parent login before
    anything else works, because its first password was printed on a sheet."""

    permission_classes = [IsAuthenticated]
    throttle_scope = "login"

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if user.role == Role.STUDENT:
            return Response(
                {"detail": "Student passwords can only be reset by the college office."},
                status=status.HTTP_403_FORBIDDEN,
            )
        current = serializer.validated_data["current_password"]
        new = serializer.validated_data["new_password"]

        if not user.check_password(current):
            return Response(
                {"current_password": ["That is not your current password."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if new == current:
            return Response(
                {"new_password": ["Choose a password different from the current one."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            validate_password(new, user)
        except DjangoValidationError as exc:
            return Response({"new_password": list(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new)
        user.must_change_password = False
        user.save(update_fields=["password", "must_change_password"])
        # Changing the password invalidates every session; keep this one alive.
        update_session_auth_hash(request, user)

        if user.school_id:
            AuditLog.objects.create(
                school=user.school,
                actor=user,
                action=AuditLog.Action.PASSWORD_CHANGED,
                summary=f"{user.username} changed their password",
                target_model="accounts.User",
                target_id=str(user.pk),
                ip_address=_client_ip(request),
            )
        return Response({"changed": True, "user": _serialise_user(user, school_of(request))})
