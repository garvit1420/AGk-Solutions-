"""The tenant root (School) and the structures hanging off it."""

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from apps.core.settings_registry import term_label
from apps.core.models import TenantModel, TimeStampedModel

def private_storage():
    """Files here sit outside MEDIA_ROOT, which the web server may publish."""
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)


phone_validator = RegexValidator(
    regex=r"^[6-9]\d{9}$",
    message="Enter a 10-digit Indian mobile number.",
)


class School(TimeStampedModel):
    """A tenant. Every other record in the system belongs to exactly one."""

    name = models.CharField(max_length=200)
    code = models.SlugField(
        max_length=20,
        unique=True,
        help_text="Short unique identifier, e.g. 'mbm-jodhpur'.",
    )
    board = models.CharField(
        max_length=20,
        choices=[("cbse", "CBSE"), ("rbse", "RBSE"), ("icse", "ICSE"), ("other", "Other")],
        default="cbse",
    )

    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=10, blank=True, validators=[phone_validator])
    logo = models.ImageField(upload_to="school_logos/", blank=True, null=True)

    # --- Policy switches, so behaviour differs per school without code changes ---
    minimum_attendance_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=75,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Attendance below this is flagged for review.",
    )
    fee_gate_enabled = models.BooleanField(
        default=True,
        help_text="Block exam eligibility when fees are unpaid.",
    )
    fee_gate_from_class = models.PositiveSmallIntegerField(
        "fee gate from semester",
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        help_text=(
            "Lowest semester at which unpaid fees block the exam itself. Below "
            "this, the grade card is withheld instead."
        ),
    )
    no_detention_up_to_class = models.PositiveSmallIntegerField(
        "automatic promotion up to semester",
        default=0,
        validators=[MaxValueValidator(12)],
        help_text=(
            "Students up to this semester are always promoted; failed subjects are "
            "still listed for remedial support. 0 disables it."
        ),
    )
    compartment_max_subjects = models.PositiveSmallIntegerField(
        default=2,
        validators=[MaxValueValidator(5)],
        help_text=(
            "Above the automatic-promotion semester, failing up to this many subjects "
            "means a supplementary exam; more means the year is repeated."
        ),
    )

    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "college"

    def __str__(self):
        return self.name


class AcademicYear(TenantModel):
    """A session such as 2025-26. Exactly one may be current per school."""

    name = models.CharField(max_length=20, help_text="e.g. 2025-26")
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "name"], name="unique_academic_year_per_school"
            ),
            # Guarantees at most one current year per school at database level,
            # so a race between two admins cannot create a second one.
            models.UniqueConstraint(
                fields=["school"],
                condition=models.Q(is_current=True),
                name="one_current_academic_year_per_school",
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__gt=models.F("start_date")),
                name="academic_year_ends_after_start",
            ),
        ]

    def __str__(self):
        return self.name


class ClassLevel(TenantModel):
    """A semester, e.g. Semester 3. Subjects and exam schemes attach here."""

    number = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    name = models.CharField(max_length=50, blank=True, help_text="Defaults to the term label and number, e.g. 'Semester 3'.")

    class Meta:
        ordering = ["number"]
        verbose_name = "semester"
        constraints = [
            models.UniqueConstraint(
                fields=["school", "number"], name="unique_class_level_per_school"
            )
        ]

    def __str__(self):
        return self.name or f"{term_label(self.school)} {self.number}"

    def save(self, *args, **kwargs):
        if not self.name:
            self.name = f"{term_label(self.school)} {self.number}"
        super().save(*args, **kwargs)


class Section(TenantModel):
    """A division of a semester, e.g. CSE-A, with a class coordinator in charge."""

    class_level = models.ForeignKey(ClassLevel, verbose_name="semester", on_delete=models.CASCADE, related_name="sections")
    name = models.CharField(max_length=10, help_text="e.g. A, B, C")
    class_teacher = models.ForeignKey(
        "accounts.User",
        verbose_name="class coordinator",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sections_in_charge",
    )
    room_number = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["class_level__number", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "class_level", "name"], name="unique_section_per_class"
            )
        ]

    def __str__(self):
        return f"{self.class_level} - {self.name}"


class Department(TenantModel):
    """An academic department of the college, e.g. CSE. Students and subjects belong to one."""

    code = models.CharField(max_length=10, help_text="Short code, e.g. CSE.")
    name = models.CharField(max_length=120)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["school", "code"], name="unique_department_code_per_school")
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Teacher(TenantModel):
    """A teacher's college record, one per login with the ``teacher`` role.

    Which papers they may mark is decided by ``TeacherAssignment`` rows, which
    exist before any mark does.
    """

    user = models.OneToOneField("accounts.User", on_delete=models.CASCADE, related_name="teacher")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="teachers")
    employee_no = models.CharField(max_length=30, unique=True)
    is_exam_cell = models.BooleanField(
        default=False,
        help_text="Handles every student query, photo uploads and profile corrections.",
    )

    class Meta:
        ordering = ["employee_no"]

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.employee_no})"


class Student(TenantModel):
    """A child's permanent record, independent of any one academic year."""

    class Gender(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"
        OTHER = "other", "Other"

    admission_number = models.CharField(
        max_length=30, help_text="Permanent college admission number."
    )
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=Gender.choices, blank=True)

    guardian_name = models.CharField(max_length=200, blank=True)
    guardian_phone = models.CharField(max_length=10, blank=True, validators=[phone_validator])
    guardian_email = models.EmailField(
        blank=True, help_text="Fee reminders and result notices are sent here."
    )

    is_active = models.BooleanField(default=True, help_text="Unset when the student leaves.")

    # --- College model -----------------------------------------------------
    user = models.OneToOneField(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="student",
        help_text="The student's own login, if any.",
    )
    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, null=True, blank=True, related_name="students"
    )
    semester = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    enrollment_no = models.CharField(max_length=30, blank=True)
    # Private: served only through authenticated endpoints, never by its URL.
    photo = models.ImageField(upload_to="photos/", storage=private_storage, blank=True)

    class Meta:
        ordering = ["first_name", "last_name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "admission_number"],
                name="unique_admission_number_per_school",
            ),
            models.UniqueConstraint(
                fields=["school", "enrollment_no"],
                condition=~models.Q(enrollment_no=""),
                name="unique_enrollment_no_per_school",
            ),
        ]
        indexes = [
            models.Index(fields=["school", "is_active"]),
            models.Index(fields=["department", "semester"], name="student_dept_semester_idx"),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.admission_number})"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()


class Enrolment(TenantModel):
    """Places a student in one section for one academic year.

    Separating this from :class:`Student` is what lets the system keep history:
    the same child appears in Class 6-A one year and Class 7-B the next, and
    past results stay attached to the class they were earned in.
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        TRANSFERRED = "transferred", "Transferred Out"
        WITHDRAWN = "withdrawn", "Withdrawn"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="enrolments")
    academic_year = models.ForeignKey(
        AcademicYear, on_delete=models.CASCADE, related_name="enrolments"
    )
    section = models.ForeignKey(Section, on_delete=models.RESTRICT, related_name="enrolments")
    roll_number = models.PositiveSmallIntegerField(
        help_text="Roll number within the section for this year."
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    enrolled_on = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["section", "roll_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "academic_year", "student"],
                name="one_enrolment_per_student_per_year",
            ),
            models.UniqueConstraint(
                fields=["school", "academic_year", "section", "roll_number"],
                name="unique_roll_number_per_section_per_year",
            ),
        ]
        indexes = [models.Index(fields=["school", "academic_year", "section"])]

    def __str__(self):
        return f"{self.student.full_name} - {self.section} (Roll {self.roll_number})"

class GuardianLink(TenantModel):
    """Lets a parent's login see, and pay fees for, one student.

    A parent with two children has two links; a child with two guardians can be
    linked to two logins. The link is what the parent portal checks before it
    shows or charges anything, so a parent can never reach another family's child.
    """

    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="guardian_links"
    )
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="guardian_links")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["school", "user", "student"], name="one_guardian_link_per_pair"
            )
        ]
        indexes = [models.Index(fields=["school", "user"])]

    def __str__(self):
        return f"{self.user.username} -> {self.student.full_name}"
