"""Subjects, exam structure and grading — all of it configuration, not code.

A school describes its own assessment system by filling these tables:

    ExamScheme ("CBSE 2025-26, Classes 9-10")
      └─ Term ("Term 1", 50% of the final result)
          └─ AssessmentComponent ("Periodic Test", max 10)
                                 ("Half Yearly Exam", max 80)

    GradeScale ("CBSE 2025-26")
      └─ GradeBand (91-100 -> A1), (81-90 -> A2), ...

The same four tables express CBSE, RBSE or a private school's own system, so
supporting a new board means seeding rows rather than editing Python.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import TenantModel


class Subject(TenantModel):
    """A subject as taught to one class level."""

    class Kind(models.TextChoices):
        SCHOLASTIC = "scholastic", "Academic"
        CO_SCHOLASTIC = "co_scholastic", "Co-curricular"

    class_level = models.ForeignKey(
        "schools.ClassLevel",
        verbose_name="semester", on_delete=models.CASCADE, related_name="subjects"
    )
    department = models.ForeignKey(
        "schools.Department",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="subjects",
        help_text="College model: the department that teaches this subject.",
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, help_text="e.g. MATH, ENG")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.SCHOLASTIC)
    is_optional = models.BooleanField(
        default=False,
        help_text="Optional subjects are not expected for every student.",
    )

    class CourseType(models.TextChoices):
        THEORY = "theory", "Theory"
        PRACTICAL = "practical", "Practical"
        PROJECT = "project", "Project"

    credits = models.DecimalField(
        max_digits=3, decimal_places=1, default=Decimal("3"), validators=[MinValueValidator(0)]
    )
    course_type = models.CharField(max_length=10, choices=CourseType.choices, default=CourseType.THEORY)
    display_order = models.PositiveSmallIntegerField(
        default=0, help_text="Row order on the grade card."
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["class_level__number", "display_order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "class_level", "code"],
                name="unique_subject_code_per_class",
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.class_level})"

    @property
    def is_graded_only(self):
        """Co-scholastic subjects carry a grade but no marks toward the total."""
        return self.kind == self.Kind.CO_SCHOLASTIC


class ExamScheme(TenantModel):
    """A named assessment structure, applied to one or more class levels."""

    name = models.CharField(max_length=120)
    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="exam_schemes"
    )
    class_levels = models.ManyToManyField(
        "schools.ClassLevel",
        verbose_name="semesters",
        related_name="exam_schemes",
        help_text="Semesters assessed under this scheme.",
    )
    passing_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("33.00"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    grade_scale = models.ForeignKey(
        "academics.GradeScale", on_delete=models.RESTRICT, related_name="exam_schemes"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "academic_year", "name"],
                name="unique_exam_scheme_per_year",
            )
        ]

    def __str__(self):
        return self.name

    @property
    def total_term_weight(self):
        return sum((t.weight_percent for t in self.terms.all()), Decimal("0"))

    def clean(self):
        super().clean()
        # Terms are unsaved until the scheme exists, so only check an existing one.
        if self.pk and self.terms.exists():
            total = self.total_term_weight
            if total != Decimal("100.00"):
                raise ValidationError(
                    f"Term weights must total 100%, currently {total}%."
                )


class Term(TenantModel):
    """An assessment period contributing a fixed share of the final result."""

    exam_scheme = models.ForeignKey(ExamScheme, on_delete=models.CASCADE, related_name="terms")
    name = models.CharField(max_length=60, help_text="e.g. Term 1, Half Yearly")
    sequence = models.PositiveSmallIntegerField(default=1)
    weight_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Share of the final result, e.g. 50 for each of two terms.",
    )
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["exam_scheme", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "exam_scheme", "name"], name="unique_term_name_per_scheme"
            ),
            models.UniqueConstraint(
                fields=["school", "exam_scheme", "sequence"],
                name="unique_term_sequence_per_scheme",
            ),
        ]

    def __str__(self):
        return f"{self.exam_scheme.name} - {self.name}"

    @property
    def total_max_marks(self):
        """Maximum obtainable in this term, counting only components that score."""
        return sum(
            (c.max_marks for c in self.components.all() if c.counts_toward_total),
            Decimal("0"),
        )


class AssessmentComponent(TenantModel):
    """One scored item inside a term, e.g. a periodic test or the main paper."""

    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name="components")
    name = models.CharField(max_length=80, help_text="e.g. Periodic Test, Half Yearly Exam")
    code = models.CharField(max_length=20, help_text="Used as the spreadsheet column key.")
    max_marks = models.DecimalField(
        max_digits=6, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    sequence = models.PositiveSmallIntegerField(default=1)
    is_practical = models.BooleanField(default=False)

    class Part(models.TextChoices):
        INTERNAL = "internal", "Internal"
        EXTERNAL = "external", "External"
        PRACTICAL = "practical", "Practical"

    part = models.CharField(
        max_length=10,
        choices=Part.choices,
        blank=True,
        help_text="Tabulation column. Left blank, it is worked out from the name.",
    )
    counts_toward_total = models.BooleanField(
        default=True,
        help_text="Unset for components recorded for information only.",
    )

    class Meta:
        ordering = ["term", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "term", "code"], name="unique_component_code_per_term"
            )
        ]

    def __str__(self):
        return f"{self.term.name} - {self.name} (max {self.max_marks})"

    def save(self, *args, **kwargs):
        if not self.part:
            self.part = self.guess_part(self.name, self.code, self.is_practical)
        super().save(*args, **kwargs)

    @staticmethod
    def guess_part(name, code, is_practical):
        text = f"{name} {code}".lower()
        if is_practical or "practical" in text:
            return "practical"
        if any(word in text for word in ("mid", "internal", "periodic", "unit", "assignment")):
            return "internal"
        return "external"


class GradeScale(TenantModel):
    """A named set of grade bands, e.g. the CBSE A1-E scale."""

    name = models.CharField(max_length=100)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "name"], name="unique_grade_scale_name_per_school"
            )
        ]

    def __str__(self):
        return self.name

    def band_for(self, percent):
        """Returns the band for ``percent``: the one with the highest minimum
        the score reaches.

        Bands are written as whole numbers (81-90, 91-100), but scores are
        fractional. Matching on ``max_percent`` would give 90.5% no grade at
        all, so only the lower bound decides, as boards grade in practice.
        """
        if percent is None:
            return None
        value = Decimal(str(percent))
        if value < 0 or value > 100:
            return None
        return self.bands.filter(min_percent__lte=value).order_by("-min_percent").first()

    def grade_for(self, percent):
        band = self.band_for(percent)
        return band.grade if band else None


class GradeBand(TenantModel):
    """A percentage range mapped to a grade label."""

    grade_scale = models.ForeignKey(GradeScale, on_delete=models.CASCADE, related_name="bands")
    grade = models.CharField(max_length=5, help_text="e.g. A1, B2, E")
    min_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    max_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    description = models.CharField(max_length=60, blank=True)
    is_pass = models.BooleanField(default=True)
    grade_point = models.DecimalField(
        max_digits=3, decimal_places=1, null=True, blank=True, validators=[MinValueValidator(0)]
    )

    class Meta:
        ordering = ["grade_scale", "-min_percent"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "grade_scale", "grade"],
                name="unique_grade_per_scale",
            ),
            models.CheckConstraint(
                condition=models.Q(max_percent__gte=models.F("min_percent")),
                name="grade_band_range_is_ordered",
            ),
        ]

    def __str__(self):
        return f"{self.grade} ({self.min_percent}-{self.max_percent}%)"

    def clean(self):
        super().clean()
        if self.min_percent is None or self.max_percent is None:
            return
        # Overlapping bands would make the grade for a mark ambiguous, which is
        # the kind of silent error this whole project exists to prevent.
        overlapping = (
            GradeBand.objects.filter(
                grade_scale=self.grade_scale,
                min_percent__lte=self.max_percent,
                max_percent__gte=self.min_percent,
            )
            .exclude(pk=self.pk)
            .first()
        )
        if overlapping:
            raise ValidationError(
                f"This range overlaps the existing band {overlapping}."
            )


class TeacherAssignment(TenantModel):
    """Records that a teacher is responsible for one subject in one section.

    This is an authorisation record, not just a timetable: mark upload is
    checked against it, so a teacher cannot submit marks for a class they do
    not teach.
    """

    academic_year = models.ForeignKey(
        "schools.AcademicYear", on_delete=models.CASCADE, related_name="teacher_assignments"
    )
    teacher = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="assignments"
    )
    section = models.ForeignKey(
        "schools.Section", on_delete=models.CASCADE, related_name="teacher_assignments"
    )
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="assignments")

    class Meta:
        ordering = ["section", "subject"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "academic_year", "section", "subject"],
                name="one_teacher_per_subject_per_section",
            )
        ]
        indexes = [models.Index(fields=["school", "teacher", "academic_year"])]

    def __str__(self):
        return f"{self.teacher} - {self.subject.name} - {self.section}"

    def clean(self):
        super().clean()
        # A subject belongs to a class level; assigning it to a section of a
        # different class would silently produce marks against the wrong paper.
        if self.subject_id and self.section_id:
            if self.subject.class_level_id != self.section.class_level_id:
                raise ValidationError(
                    {"subject": "This subject belongs to a different semester."}
                )
