"""AI study analysis: a question paper and a student's answer sheet, read by a
multimodal model, turned into a list of what to improve.

A teacher runs it for a class and releases it after review. The estimate is never
a mark by itself: marks are written only when the teacher approves them.
"""

from django.db import models

from apps.core.models import TenantModel


class AnalysisBatch(TenantModel):
    """One upload by a teacher, covering many students of one paper."""

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        CANCELLED = "cancelled", "Cancelled"

    class Kind(models.TextChoices):
        FEEDBACK = "feedback", "AI analysis"  # advice for the student
        MARKING = "marking", "Copy checking"  # marks for the teacher to approve

    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.FEEDBACK)

    paper = models.ForeignKey("exams.Exam", on_delete=models.CASCADE, related_name="analysis_batches")
    teacher = models.ForeignKey(
        "schools.Teacher", on_delete=models.CASCADE, related_name="analysis_batches"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    total = models.PositiveSmallIntegerField(default=0)
    # What the teacher told the model to check the sheets against.
    syllabus = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    done = models.PositiveSmallIntegerField(default=0)
    failed = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "analysis batches"

    def __str__(self):
        return f"Batch {self.pk}: {self.done}/{self.total}"


class StudyAnalysis(TenantModel):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        RELEASED = "released", "Released"

    FINISHED = (Status.DONE, Status.FAILED, Status.CANCELLED, Status.RELEASED)

    student = models.ForeignKey(
        "schools.Student", on_delete=models.CASCADE, related_name="study_analyses"
    )
    subject = models.ForeignKey(
        "academics.Subject", on_delete=models.CASCADE, related_name="study_analyses"
    )
    paper = models.ForeignKey(
        "exams.Exam", on_delete=models.SET_NULL, null=True, blank=True, related_name="study_analyses"
    )
    # Null only on analyses students made before teachers took this over.
    batch = models.ForeignKey(
        AnalysisBatch, on_delete=models.CASCADE, null=True, blank=True, related_name="analyses"
    )
    created_by_teacher = models.ForeignKey(
        "schools.Teacher", on_delete=models.SET_NULL, null=True, blank=True, related_name="analyses"
    )
    released_at = models.DateTimeField(null=True, blank=True)
    released_by_teacher = models.ForeignKey(
        "schools.Teacher", on_delete=models.SET_NULL, null=True, blank=True, related_name="released_analyses"
    )
    teacher_note = models.CharField(max_length=500, blank=True)
    edited = models.BooleanField(default=False)
    # The total the teacher approved into the marks register, if any.
    marks_approved = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    marks_approved_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    step = models.CharField(max_length=40, blank=True)
    error = models.CharField(max_length=300, blank=True)
    provider = models.CharField(max_length=40, blank=True)
    model = models.CharField(max_length=80, blank=True)
    llm_calls = models.PositiveSmallIntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    result_json = models.JSONField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "study analyses"
        indexes = [
            models.Index(fields=["student", "-created_at"], name="analysis_student_created_idx"),
        ]

    def __str__(self):
        return f"Analysis {self.pk} ({self.status})"

    @property
    def is_finished(self):
        return self.status in self.FINISHED


class StudyUpload(TenantModel):
    class Kind(models.TextChoices):
        QUESTION_PAPER = "question_paper", "Question paper"
        ANSWER_SHEET = "answer_sheet", "Answer sheet"

    # An answer sheet belongs to one analysis; a question paper to its batch.
    analysis = models.ForeignKey(
        StudyAnalysis, on_delete=models.CASCADE, null=True, blank=True, related_name="uploads"
    )
    batch = models.ForeignKey(
        AnalysisBatch, on_delete=models.CASCADE, null=True, blank=True, related_name="uploads"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    sequence = models.PositiveSmallIntegerField(default=1)
    # Relative to settings.PRIVATE_MEDIA_ROOT, which no URL serves.
    stored_path = models.CharField(max_length=255, blank=True)
    original_name = models.CharField(max_length=255)
    mime = models.CharField(max_length=40)
    size_bytes = models.PositiveIntegerField()
    pages = models.PositiveSmallIntegerField(default=1)
    # What was read from the file, so the teacher can compare it with the file.
    extracted_text = models.TextField(blank=True)
    # The teacher saw this text, and may have corrected it, before sending it. It
    # is then what gets read, not the file.
    text_reviewed = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["analysis", "kind", "sequence"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.original_name}"


class StudyAnalysisStep(TenantModel):
    """One stage of one run, so the student can watch it progress."""

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    analysis = models.ForeignKey(StudyAnalysis, on_delete=models.CASCADE, related_name="steps")
    seq = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=40)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    detail = models.JSONField(null=True, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["analysis", "seq"]
        constraints = [
            models.UniqueConstraint(fields=["analysis", "seq"], name="one_step_per_seq")
        ]

    def __str__(self):
        return f"{self.analysis_id}#{self.seq} {self.name} ({self.status})"


class StudentWeakness(TenantModel):
    """Long-term memory: a topic this student has been weak in before."""

    student = models.ForeignKey(
        "schools.Student", on_delete=models.CASCADE, related_name="weaknesses"
    )
    subject = models.ForeignKey(
        "academics.Subject", on_delete=models.CASCADE, related_name="student_weaknesses"
    )
    topic = models.CharField(max_length=120)
    times_seen = models.PositiveIntegerField(default=1)
    last_seen_at = models.DateTimeField()

    class Meta:
        ordering = ["-times_seen", "topic"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "subject", "topic"], name="one_weakness_per_topic"
            )
        ]

    def __str__(self):
        return f"{self.topic} x{self.times_seen}"


class StudyChatMessage(TenantModel):
    """One turn of a student's private chat with the study assistant.

    Clearing the chat blanks today's rows rather than deleting them, so the
    daily limit cannot be reset by clearing.
    """

    class Role(models.TextChoices):
        USER = "user", "Student"
        ASSISTANT = "assistant", "Assistant"

    student = models.ForeignKey(
        "schools.Student", on_delete=models.CASCADE, related_name="study_chat_messages"
    )
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.TextField(blank=True)
    cleared = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["student", "created_at"], name="chat_student_created_idx")]

    def __str__(self):
        return f"{self.role} message {self.pk}"

