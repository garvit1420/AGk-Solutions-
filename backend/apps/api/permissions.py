"""Role-based API permissions.

Each permission class names the roles it admits, mirroring the role groups in
:mod:`apps.accounts.constants` so the API and the server-rendered views cannot
drift apart.
"""

from rest_framework.permissions import BasePermission

from apps.accounts import constants
from apps.core.tenancy import school_of


class HasSchool(BasePermission):
    """Requires an authenticated user with an active school."""

    message = "Your account is not linked to a college."

    def has_permission(self, request, view):
        return school_of(request) is not None


class RolePermission(HasSchool):
    """Base for role checks. Subclasses set ``allowed_roles``."""

    allowed_roles: tuple = ()
    message = "Your role cannot perform this action."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return request.user.role in self.allowed_roles


class CanConfigureSchool(RolePermission):
    allowed_roles = constants.CONFIGURATION_ROLES


class CanEnterMarks(RolePermission):
    allowed_roles = constants.MARK_ENTRY_ROLES


class CanResolveDiscrepancies(RolePermission):
    allowed_roles = constants.RESOLUTION_ROLES


class CanManageClass(RolePermission):
    """The class teacher's page. Which section is checked by the view itself."""

    allowed_roles = constants.RESOLUTION_ROLES


class CanManageFees(RolePermission):
    allowed_roles = constants.FEE_ROLES


class CanOverride(RolePermission):
    """Overriding eligibility and publishing results are principal-only."""

    allowed_roles = constants.OVERRIDE_ROLES


class IsSchoolStaff(RolePermission):
    allowed_roles = constants.STAFF_ROLES


class IsParent(RolePermission):
    """A family-portal login: a parent, or a student using their own login.

    Both reach only the students they are linked to through a GuardianLink (a
    student is linked to themselves), so the portal code is the same for both.
    Blocked until the temporary password has been changed.
    """

    allowed_roles = (constants.Role.PARENT, constants.Role.STUDENT)

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.user.must_change_password:
            self.message = "Change your temporary password before using the portal."
            return False
        return True


class ReadOnlyForStaff(HasSchool):
    """Any staff member may read; writing requires a stricter permission."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return request.user.is_school_staff
        return False
