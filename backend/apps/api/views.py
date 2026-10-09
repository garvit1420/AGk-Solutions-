"""Authentication endpoints for the React client.

Flow used by the frontend:

1. ``GET  /api/auth/session/``  sets the CSRF cookie and reports who is logged
   in, so a refreshed page can restore its session.
2. ``POST /api/auth/login/``   signs in and starts a session.
3. ``POST /api/auth/logout/``  ends it.

No token is ever returned to JavaScript. The session lives in an HttpOnly
cookie that page scripts cannot read.
"""

from django.contrib.auth import authenticate, login, logout
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.core.tenancy import school_of


def _client_ip(request):
    # X-Forwarded-For is deliberately ignored: any client can set it, so
    # trusting it would let an attacker write a fake IP into the audit log.
    # Behind a reverse proxy, configure the proxy to set REMOTE_ADDR instead.
    return request.META.get("REMOTE_ADDR")


def _serialise_user(user, school):
    return {
        "id": user.pk,
        "username": user.username,
        "full_name": user.get_full_name(),
        "role": user.role,
        "role_label": user.get_role_display(),
        "must_change_password": user.must_change_password,
        "is_superuser": user.is_superuser,
        "school": (
            {
                "id": school.pk,
                "name": school.name,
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
        user = authenticate(
            request,
            username=username,
            password=serializer.validated_data["password"],
        )

        if user is None:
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

        # Django cycles the session key here, which prevents session fixation.
        login(request, user)

        return Response({"authenticated": True, "user": _serialise_user(user, user.school)})

    def _log_failed_attempt(self, request, username):
        """Records the attempt against the school the username belongs to.

        Usernames are namespaced as ``<school-code>.<name>``. An attempt on an
        unknown username has no school to file it under, so nothing is written
        rather than inventing a tenant for it.
        """
        from apps.accounts.models import User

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
