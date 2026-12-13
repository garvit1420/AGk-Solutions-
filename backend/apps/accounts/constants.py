"""Role definitions, kept free of model imports so any module can use them."""

from django.db import models


class Role(models.TextChoices):
    PRINCIPAL = "principal", "Principal"
    ADMIN = "admin", "College Admin"
    ACCOUNTANT = "accountant", "Accountant"
    CLASS_TEACHER = "class_teacher", "Class Coordinator"
    SUBJECT_TEACHER = "subject_teacher", "Subject Teacher"
    PARENT = "parent", "Parent"
    STUDENT = "student", "Student"
    #: The college model's teacher: writes marks for assigned papers only.
    TEACHER = "teacher", "Teacher"


#: Roles permitted to change college-wide configuration.
CONFIGURATION_ROLES = (Role.PRINCIPAL, Role.ADMIN)

#: Roles permitted to upload marks or exam attendance.
MARK_ENTRY_ROLES = (Role.SUBJECT_TEACHER, Role.CLASS_TEACHER, Role.ADMIN, Role.PRINCIPAL)

#: Roles permitted to resolve flagged discrepancies.
RESOLUTION_ROLES = (Role.CLASS_TEACHER, Role.ADMIN, Role.PRINCIPAL)

#: Roles permitted to record fee payments.
FEE_ROLES = (Role.ACCOUNTANT, Role.ADMIN, Role.PRINCIPAL)

#: Only the principal may override a failed eligibility check or publish
#: results. Both actions are recorded in the audit log.
OVERRIDE_ROLES = (Role.PRINCIPAL,)

#: Roles that belong to school staff rather than parents.
STAFF_ROLES = (
    Role.PRINCIPAL,
    Role.ADMIN,
    Role.ACCOUNTANT,
    Role.CLASS_TEACHER,
    Role.SUBJECT_TEACHER,
)
