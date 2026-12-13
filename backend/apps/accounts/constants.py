"""Role definitions, kept free of model imports so any module can use them."""

from django.db import models


class Role(models.TextChoices):
    PRINCIPAL = "principal", "Principal"
    #: Writes marks for assigned papers only.
    TEACHER = "teacher", "Teacher"
    STUDENT = "student", "Student"


#: The office is run by the principal. These groups name what each permission is
#: for, so a view says why it is restricted.
CONFIGURATION_ROLES = (Role.PRINCIPAL,)
MARK_ENTRY_ROLES = (Role.PRINCIPAL,)
RESOLUTION_ROLES = (Role.PRINCIPAL,)
FEE_ROLES = (Role.PRINCIPAL,)
OVERRIDE_ROLES = (Role.PRINCIPAL,)

#: Roles that may open the office screens. Teachers and students have their own areas.
STAFF_ROLES = (Role.PRINCIPAL,)
