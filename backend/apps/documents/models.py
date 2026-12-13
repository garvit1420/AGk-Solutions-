"""Document projects: the stored state of the document studio.

A :class:`DocumentProject` is one named workspace ("CSE 7th Semester ID
Cards"). It keeps everything needed to regenerate its documents without
repeating any setup: the template, its information sources, the relationships
between them, computed fields and every generation run.

Information is kept per source. Each :class:`DataSource` stores the original
file and its extracted records, each record carrying its row number in that
file, so any value on a generated document can be traced back to the cell it
came from.
"""

from django.db import models

from apps.core.models import TenantModel


class DocumentKind(models.TextChoices):
    ID_CARD = "id_card", "ID cards"
    ADMIT_CARD = "admit_card", "Admit cards"
    RESULT = "result", "Results"
    OTHER = "other", "Other documents"


class DocumentProject(TenantModel):
    name = models.CharField(max_length=160)
    kind = models.CharField(max_length=20, choices=DocumentKind.choices)
    template = models.JSONField(default=dict, help_text="Page and elements, as edited in the builder.")
    template_origin = models.CharField(
        max_length=120, blank=True, help_text="Starter template key, or the name of the imported file."
    )
    primary_source = models.ForeignKey(
        "DataSource", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    identity_column = models.CharField(
        max_length=80, blank=True, help_text="Column of the primary source that identifies each document."
    )
    title_ref = models.CharField(max_length=120, blank=True, help_text="Attribute used to name each document.")
    relationships = models.JSONField(default=list)
    computed_fields = models.JSONField(default=list)
    settings = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(
        default=1, help_text="Raised on every saved change; a run records the revision it was built from."
    )
    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="document_projects"
    )
    updated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["school", "-updated_at"])]

    def __str__(self):
        return self.name


class DocumentAsset(TenantModel):
    """An image used by a template or supplied as a photo: never public media.

    Assets are served through an authenticated, school-scoped endpoint, since
    student photographs are personal data.
    """

    class Kind(models.TextChoices):
        IMAGE = "image", "Template image"
        PHOTO = "photo", "Photograph"
        BACKGROUND = "background", "Imported page"

    project = models.ForeignKey(
        DocumentProject, on_delete=models.CASCADE, null=True, blank=True, related_name="assets"
    )
    source = models.ForeignKey(
        "DataSource", on_delete=models.CASCADE, null=True, blank=True, related_name="assets"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.IMAGE)
    file = models.FileField(upload_to="document_assets/%Y/%m/")
    original_name = models.CharField(max_length=255, blank=True)
    content_type = models.CharField(max_length=60, default="image/png")
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.original_name or f"asset {self.pk}"


class DataSource(TenantModel):
    """One information source: an uploaded document or a dataset of the school."""

    class Kind(models.TextChoices):
        SPREADSHEET = "spreadsheet", "Spreadsheet"
        PHOTOS = "photos", "Photographs"
        SCHOOL = "school", "College records"
        DOCUMENT = "document", "Document"

    class Status(models.TextChoices):
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"
        UNSUPPORTED = "unsupported", "Not supported yet"

    project = models.ForeignKey(DocumentProject, on_delete=models.CASCADE, related_name="sources")
    name = models.CharField(max_length=160)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.READY)
    message = models.CharField(max_length=500, blank=True)
    original_filename = models.CharField(max_length=255, blank=True)
    stored_file = models.FileField(upload_to="document_sources/%Y/%m/", blank=True)
    file_sha256 = models.CharField(max_length=64, blank=True)
    extractor = models.CharField(max_length=40, blank=True)
    options = models.JSONField(default=dict, blank=True, help_text="Sheet, header row, or college dataset filters.")
    columns = models.JSONField(default=list)
    records = models.JSONField(default=list)
    record_count = models.PositiveIntegerField(default=0)
    extracted_at = models.DateTimeField(null=True, blank=True)
    uploaded_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return self.name


class GenerationRun(TenantModel):
    """One execution of the pipeline and its resulting drafts."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"

    project = models.ForeignKey(DocumentProject, on_delete=models.CASCADE, related_name="runs")
    number = models.PositiveIntegerField()
    project_revision = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    template_snapshot = models.JSONField(default=dict)
    source_snapshot = models.JSONField(default=list, help_text="Each source's name, file and record count.")
    summary = models.JSONField(default=dict)
    unmatched = models.JSONField(default=list)
    config_issues = models.JSONField(default=list)
    review = models.JSONField(default=dict, help_text="Outcome of the discrepancy review hook.")
    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    approved_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["school", "project", "number"], name="unique_run_number_per_project")
        ]

    def __str__(self):
        return f"{self.project} run {self.number}"


class GeneratedDocument(TenantModel):
    class Status(models.TextChoices):
        READY = "ready", "Ready"
        NEEDS_REVIEW = "needs_review", "Needs review"
        INCOMPLETE = "incomplete", "Incomplete"
        BLOCKED = "blocked", "Blocked"

    run = models.ForeignKey(GenerationRun, on_delete=models.CASCADE, related_name="documents")
    index = models.PositiveIntegerField()
    identity = models.CharField(max_length=200, blank=True)
    title = models.CharField(max_length=255, blank=True)
    primary_row = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices)
    values = models.JSONField(default=dict, help_text="Resolved value per template element.")
    issues = models.JSONField(default=list)
    findings = models.JSONField(default=list, help_text="Discrepancy findings from the review hook.")
    attributes = models.JSONField(default=dict, help_text="Each attribute used, with value and provenance.")
    links = models.JSONField(default=dict, help_text="Which record of each source this document was built from.")
    approved = models.BooleanField(default=False)
    excluded = models.BooleanField(default=False, help_text="Left out of batch print, export and approval, without deleting it.")

    class Meta:
        ordering = ["run", "index"]
        constraints = [
            models.UniqueConstraint(fields=["school", "run", "index"], name="unique_document_index_per_run")
        ]
        indexes = [models.Index(fields=["school", "run", "status"])]

    def __str__(self):
        return self.title or f"Document {self.index}"
