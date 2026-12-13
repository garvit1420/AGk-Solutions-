"""Authentication. Extends Django's own user model rather than replacing it.

Subclassing ``AbstractUser`` keeps Django's audited password hashing, session
handling and login throttling hooks intact, and adds only the two fields this
system needs: the school a user belongs to, and their role.

Usernames stay globally unique, as Django requires. Because two schools may
each want a teacher called ``rkumar``, usernames are namespaced by school code
at creation time (``sunrise-jodhpur.rkumar``); see
:meth:`UserManager.create_staff_user`.
"""

from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils.text import slugify

from .constants import STAFF_ROLES, Role

phone_validator = RegexValidator(
    regex=r"^[6-9]\d{9}$",
    message="Enter a 10-digit Indian mobile number.",
)


class UserManager(DjangoUserManager):
    def create_staff_user(self, school, role, short_username, password=None, **extra):
        """Creates a school user with a username namespaced to their school."""
        short = slugify(short_username)
        if not short:
            # slugify drops non-Latin letters, so "राम" would otherwise become
            # the bare username "<school>." and collide with the next one.
            raise ValueError(
                "Username must contain English letters or digits, e.g. 'ram' or 'teacher1'."
            )
        username = f"{school.code}.{short}"
        return self.create_user(
            username=username, password=password, school=school, role=role, **extra
        )

    def staff_of(self, school):
        return self.filter(school=school, role__in=STAFF_ROLES, is_active=True)


class LoginThrottle(models.Model):
    """Failed sign-ins for one username. See :mod:`apps.accounts.lockout`."""

    username = models.CharField(max_length=150, unique=True)
    failures = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.username


class User(AbstractUser):
    # Null only for platform superusers, who sit above every tenant.
    school = models.ForeignKey(
        "schools.School",
        on_delete=models.CASCADE,
        related_name="users",
        null=True,
        blank=True,
    )
    role = models.CharField(max_length=20, choices=Role.choices, blank=True)
    phone = models.CharField(max_length=10, blank=True, validators=[phone_validator])

    must_change_password = models.BooleanField(
        default=False,
        help_text="Set when an admin issues a temporary password.",
    )

    objects = UserManager()

    class Meta:
        ordering = ["username"]
        indexes = [models.Index(fields=["school", "role"])]

    def __str__(self):
        label = self.get_full_name() or self.username
        return f"{label} ({self.get_role_display()})" if self.role else label

    def clean(self):
        super().clean()
        # A tenant user without a school would bypass every scoping filter, and
        # a superuser pinned to one school would be a confusing half-tenant.
        if self.is_superuser:
            if self.school_id is not None:
                raise ValidationError(
                    {"school": "Platform superusers must not belong to a college."}
                )
        elif self.school_id is None:
            raise ValidationError({"school": "A college is required for non-superusers."})

    @property
    def is_school_staff(self):
        return self.role in STAFF_ROLES

    def has_role(self, *roles):
        return self.role in roles
