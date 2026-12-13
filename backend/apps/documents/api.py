"""Document studio API.

Who may use it: the principal and admins see every project of their school;
a class teacher sees the projects they created and can add school records of
their own section only. Every query is filtered by the requesting user's
school, and assets (including student photographs) are only served through
:class:`AssetFileView`, never as public media.
"""

from __future__ import annotations

import io
import re

from django.db.models import Count, Q
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.models import Term
from apps.accounts.constants import Role
from apps.api.permissions import RolePermission
from apps.core.tenancy import school_of
from apps.ingestion.sheets import build_workbook
from apps.core.settings_registry import term_label
from apps.schools.models import Section
from apps.schools.visibility import own_class_only

from . import erp_sync, services
from .engine.template import all_elements, sides
from .models import DataSource, DocumentAsset, DocumentKind, DocumentProject, GeneratedDocument, GenerationRun
from .sources import SourceError, accepted_extensions
from .sources.images import ImageRejected
from .sources.school import DATASETS
from .starter_templates import DEFAULT_STARTER, back_layouts, context_for, starter_list, starter_template
from .template_import import capabilities, import_template

STUDIO_ROLES = (Role.PRINCIPAL, Role.ADMIN, Role.CLASS_TEACHER)
MAX_TEMPLATE_JSON = 2 * 1024 * 1024
MAX_ELEMENTS = 600


class CanUseStudio(RolePermission):
    allowed_roles = STUDIO_ROLES


class UploadThrottled(APIView):
    throttle_scope = "document_uploads"


def visible_projects(request):
    projects = DocumentProject.objects.filter(school=school_of(request))
    if request.user.role == Role.CLASS_TEACHER:
        projects = projects.filter(created_by=request.user)
    return projects


def get_project(request, pk):
    return get_object_or_404(visible_projects(request), pk=pk)


def get_source(request, pk):
    return get_object_or_404(DataSource.objects.filter(project__in=visible_projects(request)).select_related("project"), pk=pk)


def get_run(request, pk):
    return get_object_or_404(GenerationRun.objects.filter(project__in=visible_projects(request)).select_related("project"), pk=pk)


# -- serialisation --------------------------------------------------------------------

def source_summary(s: DataSource):
    return {
        "id": s.pk, "name": s.name, "kind": s.kind, "status": s.status, "message": s.message,
        "original_filename": s.original_filename, "extractor": s.extractor, "options": s.options,
        "columns": s.columns, "record_count": s.record_count,
        "extracted_at": s.extracted_at, "has_file": bool(s.stored_file),
    }


def run_summary(run: GenerationRun | None):
    if run is None:
        return None
    return {
        "id": run.pk, "number": run.number, "status": run.status, "project_revision": run.project_revision,
        "summary": run.summary, "review": run.review, "created_at": run.created_at,
        "created_by": run.created_by.get_full_name() or run.created_by.username if run.created_by else None,
        "approved_at": run.approved_at,
        "approved_by": run.approved_by.get_full_name() or run.approved_by.username if run.approved_by else None,
    }


def project_detail(project: DocumentProject):
    latest = project.runs.select_related("created_by", "approved_by").order_by("-number").first()
    return {
        "id": project.pk, "name": project.name, "kind": project.kind, "kind_label": project.get_kind_display(),
        "template": project.template, "template_origin": project.template_origin,
        "primary_source": project.primary_source_id, "identity_column": project.identity_column,
        "title_ref": project.title_ref, "relationships": project.relationships,
        "computed_fields": project.computed_fields, "settings": project.settings, "revision": project.revision,
        "sources": [source_summary(s) for s in project.sources.all()],
        "latest_run": run_summary(latest),
        "created_at": project.created_at, "updated_at": project.updated_at,
    }


# -- template validation ---------------------------------------------------------------

_UNSAFE_CSS = re.compile(r"url\s*\(|expression\s*\(|@import|javascript:", re.I)


def clean_template(template):
    if not isinstance(template, dict):
        raise ValidationError({"template": "The template must be an object."})
    import json

    if len(json.dumps(template)) > MAX_TEMPLATE_JSON:
        raise ValidationError({"template": "The template is too large."})
    page = template.get("page")
    if not isinstance(page, dict):
        raise ValidationError({"template": "The template needs a page."})
    for dim in ("width", "height"):
        try:
            value = float(page.get(dim))
        except (TypeError, ValueError):
            raise ValidationError({"template": f"The page {dim} must be a number."}) from None
        if not 10 <= value <= 1200:
            raise ValidationError({"template": f"The page {dim} must be between 10 and 1200 mm."})
    back = template.get("back")
    if back is None:
        template.pop("back", None)
    elif not isinstance(back, dict) or not isinstance(back.get("elements"), list):
        raise ValidationError({"template": "The back of the page needs a list of elements."})
    if not isinstance(template.get("elements"), list) or len(all_elements(template)) > MAX_ELEMENTS:
        raise ValidationError({"template": f"A template can have at most {MAX_ELEMENTS} elements."})
    ids = set()
    for el in all_elements(template):
        if not isinstance(el, dict) or not isinstance(el.get("id"), str):
            raise ValidationError({"template": "Every element needs an id."})
        if el["id"] in ids:
            raise ValidationError({"template": f"Two elements share the id {el['id']}."})
        ids.add(el["id"])
        if el.get("type") not in ("text", "image", "shape", "table"):
            raise ValidationError({"template": f"Unknown element type {el.get('type')!r}."})
        if el.get("role", "static") not in ("static", "variable", "computed", "repeating"):
            raise ValidationError({"template": f"Unknown element role {el.get('role')!r}."})
        _strip_unsafe_css(el.get("style") or {})
    for side in sides(template):
        _strip_unsafe_css(side)
        if "backgroundOpacity" in side:
            try:
                side["backgroundOpacity"] = min(1.0, max(0.0, float(side["backgroundOpacity"])))
            except (TypeError, ValueError):
                side.pop("backgroundOpacity")
    return template


def _strip_unsafe_css(style):
    for key, value in list(style.items()):
        if isinstance(value, str) and _UNSAFE_CSS.search(value):
            style[key] = ""


# -- views ------------------------------------------------------------------------------

class MetaView(APIView):
    permission_classes = [CanUseStudio]

    def get(self, request):
        school = school_of(request)
        allowed = own_class_only(school, request.user)
        sections = Section.objects.filter(school=school).select_related("class_level")
        if allowed is not None:
            sections = sections.filter(pk__in=allowed)
        terms = Term.objects.filter(school=school, exam_scheme__academic_year__is_current=True).select_related("exam_scheme")
        return Response({
            "kinds": [{"value": k.value, "label": k.label} for k in DocumentKind],
            "starters": starter_list(context=context_for(school)),
            "back_layouts": back_layouts(context_for(school)),
            "default_starter": DEFAULT_STARTER,
            "capabilities": capabilities(),
            "accepted_extensions": accepted_extensions(),
            "school_datasets": [{"key": k, **v} for k, v in DATASETS.items()],
            "terms": [{"id": t.pk, "name": t.name, "scheme": t.exam_scheme.name} for t in terms],
            "sections": [{"id": s.pk, "label": f"{term_label(school)} {s.class_level.number}-{s.name}"} for s in sections],
            "school": {"name": school.name, "city": school.city, "board": school.get_board_display()},
            "review_connected": bool(services.reviewers()),
        })


class ProjectListView(APIView):
    permission_classes = [CanUseStudio]

    def get(self, request):
        projects = visible_projects(request).annotate(source_count=Count("sources", distinct=True)).select_related("created_by")
        kind = request.query_params.get("kind")
        if kind:
            projects = projects.filter(kind=kind)
        search = request.query_params.get("search")
        if search:
            projects = projects.filter(Q(name__icontains=search))
        out = []
        latest_runs = {}
        for run in GenerationRun.objects.filter(project__in=projects).order_by("project_id", "-number"):
            latest_runs.setdefault(run.project_id, run)
        for p in projects[:200]:
            out.append({
                "id": p.pk, "name": p.name, "kind": p.kind, "kind_label": p.get_kind_display(),
                "template": p.template, "source_count": p.source_count, "updated_at": p.updated_at,
                "created_by": p.created_by.get_full_name() or p.created_by.username if p.created_by else None,
                "latest_run": run_summary(latest_runs.get(p.pk)),
            })
        return Response(out)

    def post(self, request):
        name = str(request.data.get("name") or "").strip()
        kind = request.data.get("kind")
        if kind not in DocumentKind.values:
            raise ValidationError({"kind": "Choose what to build."})
        if not name:
            name = f"Untitled {DocumentKind(kind).label.lower()}"
        starter = request.data.get("starter") or DEFAULT_STARTER.get(kind)
        template = starter_template(starter, context_for(school_of(request))) if starter else None
        if template is None:
            raise ValidationError({"starter": "Unknown template."})
        project = DocumentProject.objects.create(
            school=school_of(request), name=name[:160], kind=kind, template=template, template_origin=starter,
            created_by=request.user, updated_by=request.user,
        )
        return Response(project_detail(project), status=status.HTTP_201_CREATED)


class ProjectDetailView(APIView):
    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        return Response(project_detail(get_project(request, pk)))

    def patch(self, request, pk):
        project = get_project(request, pk)
        data = request.data
        base = data.get("base_revision")
        if base is not None and int(base) != project.revision and project.updated_by_id != request.user.id:
            return Response({"detail": "Someone else changed this project. Reload to see their changes.",
                             "revision": project.revision}, status=status.HTTP_409_CONFLICT)
        fields = {}
        if "name" in data:
            name = str(data["name"]).strip()
            if not name:
                raise ValidationError({"name": "The project needs a name."})
            fields["name"] = name[:160]
        if "template" in data:
            fields["template"] = clean_template(data["template"])
        if "relationships" in data:
            fields["relationships"] = self._relationships(project, data["relationships"])
        if "computed_fields" in data:
            if not isinstance(data["computed_fields"], list) or len(data["computed_fields"]) > 100:
                raise ValidationError({"computed_fields": "Invalid computed fields."})
            fields["computed_fields"] = data["computed_fields"]
        if "primary_source" in data:
            sid = data["primary_source"]
            if sid is not None and not project.sources.filter(pk=sid).exists():
                raise ValidationError({"primary_source": "That source is not part of this project."})
            fields["primary_source_id"] = sid
            fields["identity_column"] = ""
        if "identity_column" in data:
            fields["identity_column"] = str(data["identity_column"] or "")[:80]
        if "title_ref" in data:
            fields["title_ref"] = str(data["title_ref"] or "")[:120]
        if "settings" in data and isinstance(data["settings"], dict):
            fields["settings"] = {**project.settings, **data["settings"]}
        if not fields:
            return Response(project_detail(project))
        services.touch(project, request.user, **fields)
        if set(fields) == {"template"}:
            return Response({"revision": project.revision, "updated_at": project.updated_at})
        return Response(project_detail(project))

    @staticmethod
    def _relationships(project, rels):
        if not isinstance(rels, list) or len(rels) > 50:
            raise ValidationError({"relationships": "Invalid relationships."})
        columns = {str(s.pk): {c["key"] for c in s.columns} for s in project.sources.all()}
        clean = []
        for r in rels:
            try:
                left, right = r["left"], r["right"]
                ls, rs = str(left["source"]), str(right["source"])
            except (KeyError, TypeError):
                raise ValidationError({"relationships": "Each relationship links a column of one source to a column of another."}) from None
            if ls == rs:
                raise ValidationError({"relationships": "Link columns of two different sources."})
            for s, c in ((ls, left.get("column")), (rs, right.get("column"))):
                if s not in columns or c not in columns[s]:
                    raise ValidationError({"relationships": "A linked column does not exist."})
            clean.append({
                "id": str(r.get("id") or f"r{len(clean) + 1}")[:40],
                "left": {"source": int(ls), "column": left["column"]},
                "right": {"source": int(rs), "column": right["column"]},
                "cardinality": "many" if r.get("cardinality") == "many" else "one",
                "match": r.get("match") if r.get("match") in ("exact", "normalized", "loose") else "normalized",
            })
        return clean

    def delete(self, request, pk):
        get_project(request, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DuplicateProjectView(APIView):
    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        copy = services.duplicate_project(get_project(request, pk), request.user)
        return Response(project_detail(copy), status=status.HTTP_201_CREATED)


class ApplyStarterView(APIView):
    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        project = get_project(request, pk)
        key = request.data.get("starter")
        template = starter_template(key, context_for(school_of(request))) if key else None
        if template is None:
            raise ValidationError({"starter": "Unknown template."})
        services.touch(project, request.user, template=template, template_origin=key)
        return Response(project_detail(project))


class ImportTemplateView(UploadThrottled):
    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        project = get_project(request, pk)
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": "Choose a Word or PDF file."})
        mode = request.data.get("mode", "editable")

        def save_image(name, data, raw=False):
            kind = DocumentAsset.Kind.BACKGROUND if raw else DocumentAsset.Kind.IMAGE
            return services.save_asset(project, data, name, kind, raw=raw).pk

        try:
            template, notes = import_template(upload.read(), upload.name, mode, save_image)
        except SourceError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        services.touch(project, request.user, template=clean_template(template), template_origin=upload.name[:120])
        return Response({**project_detail(project), "import_notes": notes})


class AssetUploadView(UploadThrottled):
    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        project = get_project(request, pk)
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": "Choose an image."})
        if upload.size > 8 * 1024 * 1024:
            raise ValidationError({"file": "The image is too large. The maximum is 8 MB."})
        try:
            asset = services.save_asset(project, upload.read(), upload.name)
        except ImageRejected as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": asset.pk, "width": asset.width, "height": asset.height, "name": asset.original_name},
                        status=status.HTTP_201_CREATED)


class AssetFileView(APIView):
    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        asset = get_object_or_404(DocumentAsset.objects.filter(school=school_of(request), project__in=visible_projects(request)), pk=pk)
        response = FileResponse(asset.file.open("rb"), content_type=asset.content_type)
        response["Cache-Control"] = "private, max-age=86400"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class SourceListView(UploadThrottled):
    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        project = get_project(request, pk)
        if project.sources.count() >= 30:
            raise ValidationError({"detail": "A project can have at most 30 sources."})
        dataset = request.data.get("dataset")
        try:
            if dataset:
                params = request.data.get("params") or {}
                if not isinstance(params, dict):
                    raise ValidationError({"params": "Invalid options."})
                source = services.ingest_school(project, request.user, dataset, params)
            else:
                files = request.FILES.getlist("files") or request.FILES.getlist("file")
                if not files:
                    raise ValidationError({"files": "Choose a file to upload."})
                source = services.ingest_upload(project, files, request.user, name=request.data.get("name"))
        except SourceError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        project.refresh_from_db()
        return Response({"source": source_summary(source), "project": project_detail(project)}, status=status.HTTP_201_CREATED)


class SourceDetailView(UploadThrottled):
    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        source = get_source(request, pk)
        try:
            offset = max(0, int(request.query_params.get("offset", 0)))
            limit = min(500, max(1, int(request.query_params.get("limit", 100))))
        except ValueError:
            offset, limit = 0, 100
        search = (request.query_params.get("search") or "").strip().casefold()
        records = source.records
        if search:
            records = [r for r in records if any(search in str(v).casefold() for k, v in r.items() if k != "_row")]
        return Response({**source_summary(source), "total": len(records), "offset": offset,
                         "records": records[offset:offset + limit]})

    def patch(self, request, pk):
        source = get_source(request, pk)
        project = source.project
        if "name" in request.data:
            name = str(request.data["name"]).strip()
            if not name:
                raise ValidationError({"name": "The source needs a name."})
            source.name = name[:160]
            source.save(update_fields=["name", "updated_at"])
            services.touch(project, request.user)
        if "delete_rows" in request.data:
            try:
                row_numbers = [int(r) for r in request.data["delete_rows"]]
            except (TypeError, ValueError):
                raise ValidationError({"delete_rows": "Give row numbers."}) from None
            source = services.delete_source_rows(project, source, request.user, row_numbers)
        options = {k: request.data[k] for k in ("sheet", "header_row", "keep_serial_rows") if k in request.data}
        if options:
            if "keep_serial_rows" in options:
                options["keep_serial_rows"] = options["keep_serial_rows"] in (True, "true", "1", 1)
            if "sheet" in options and options["sheet"] != source.options.get("sheet"):
                source.options.pop("header_row", None)
            if "header_row" in options:
                try:
                    options["header_row"] = int(options["header_row"])
                except (TypeError, ValueError):
                    raise ValidationError({"header_row": "Enter a row number."}) from None
            try:
                source = services.re_extract(project, source, request.user, options)
            except SourceError as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        project.refresh_from_db()
        return Response({"source": source_summary(source), "project": project_detail(project)})

    def delete(self, request, pk):
        source = get_source(request, pk)
        project = source.project
        source.delete()
        project.refresh_from_db()
        if project.primary_source_id is None:
            fallback = project.sources.filter(status=DataSource.Status.READY).exclude(kind=DataSource.Kind.PHOTOS).first()
            project.primary_source = fallback
        services.touch(project, request.user)
        return Response(project_detail(project))


class SourceCellView(APIView):
    """Edits one cell of an already-extracted source, for the common "blank
    cell" fix offered straight from a draft's details panel."""

    permission_classes = [CanUseStudio]

    def patch(self, request, pk):
        source = get_source(request, pk)
        project = source.project
        column = request.data.get("column")
        row = request.data.get("row")
        if not column or row is None:
            raise ValidationError({"detail": "Give a row and a column."})
        try:
            row = int(row)
        except (TypeError, ValueError):
            raise ValidationError({"row": "Give a row number."}) from None
        try:
            services.update_source_cell(project, source, request.user, row, column, request.data.get("value"))
        except SourceError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        project.refresh_from_db()
        return Response({"source": source_summary(source), "project": project_detail(project)})


class SourceExportView(APIView):
    """The extracted table as an Excel file, e.g. to correct values read from a PDF."""

    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        source = get_source(request, pk)
        columns = source.columns
        rows = [[r.get(c["key"]) if r.get(c["key"]) is not None else "" for c in columns] for r in source.records]
        data = build_workbook("Table", [c["label"] for c in columns], rows)
        safe = re.sub(r"[^A-Za-z0-9 _-]", "", source.name)[:60] or "table"
        response = HttpResponse(data if isinstance(data, bytes) else data.getvalue(),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="{safe}.xlsx"'
        return response


class SourceReplaceView(UploadThrottled):
    """Upload a new version of a source's file, keeping its links and bindings."""

    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        source = get_source(request, pk)
        project = source.project
        try:
            if source.kind == DataSource.Kind.SCHOOL:
                opts = source.options or {}
                source = services.ingest_school(project, request.user, opts.get("dataset"), opts.get("params") or {}, source=source)
            else:
                files = request.FILES.getlist("files") or request.FILES.getlist("file")
                if not files:
                    raise ValidationError({"files": "Choose the new file."})
                source = services.ingest_upload(project, files, request.user, source=source)
        except SourceError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        project.refresh_from_db()
        return Response({"source": source_summary(source), "project": project_detail(project)})


class ReadinessView(APIView):
    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        return Response(services.readiness(get_project(request, pk)))


class PreviewView(APIView):
    """Renders one record with the builder's current (possibly unsaved) template."""

    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        project = get_project(request, pk)
        template = request.data.get("template")
        if template is not None:
            template = clean_template(template)
        try:
            index = max(1, int(request.data.get("index", 1)))
        except (TypeError, ValueError):
            index = 1
        return Response(services.preview(project, template, index))


class GenerateView(APIView):
    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        project = get_project(request, pk)
        run, result = services.generate(project, request.user)
        if run is None:
            return Response({
                "detail": "The documents cannot be generated until these problems are fixed.",
                "config_issues": [i.as_dict() for i in result.config_issues],
            }, status=status.HTTP_409_CONFLICT)
        return Response(run_summary(run), status=status.HTTP_201_CREATED)


class RunListView(APIView):
    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        project = get_project(request, pk)
        return Response([run_summary(r) for r in project.runs.select_related("created_by", "approved_by")])


def document_brief(d: GeneratedDocument):
    return {
        "id": d.pk, "index": d.index, "identity": d.identity, "title": d.title, "status": d.status,
        "primary_row": d.primary_row, "approved": d.approved, "excluded": d.excluded,
        "errors": sum(1 for i in d.issues if i.get("severity") == "error"),
        "warnings": sum(1 for i in d.issues if i.get("severity") == "warning"),
        "findings": len(d.findings),
    }


def document_full(d: GeneratedDocument):
    return {**document_brief(d), "values": d.values, "issues": d.issues, "findings_list": d.findings,
            "attributes": d.attributes, "links": d.links}


class RunDetailView(APIView):
    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        run = get_run(request, pk)
        project = run.project
        return Response({
            **run_summary(run),
            "project": {"id": project.pk, "name": project.name, "kind": project.kind, "revision": project.revision},
            "template": run.template_snapshot, "sources": run.source_snapshot, "unmatched": run.unmatched,
            "config_issues": run.config_issues,
            "documents": [document_brief(d) for d in run.documents.all()],
        })


class RunDocumentsView(APIView):
    """Full documents for preview and printing. ``ids`` or ``status`` narrow the batch."""

    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        run = get_run(request, pk)
        docs = run.documents.all()
        ids = request.query_params.get("ids")
        if ids:
            try:
                docs = docs.filter(pk__in=[int(i) for i in ids.split(",") if i])
            except ValueError:
                raise ValidationError({"ids": "Invalid document ids."}) from None
        else:
            docs = docs.exclude(excluded=True)
        statuses = request.query_params.get("status")
        if statuses:
            docs = docs.filter(status__in=statuses.split(","))
        if request.query_params.get("approved") == "1":
            docs = docs.filter(approved=True)
        return Response([document_full(d) for d in docs[:2000]])


class RunReviewView(APIView):
    """Runs the built-in discrepancy engine against an already-generated run,
    on demand — not a side effect of generation."""

    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        run = get_run(request, pk)
        try:
            services.run_discrepancy_check(run, request.user)
        except services.RunStale as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        run.refresh_from_db()
        return Response(run_summary(run))


class ApproveRunView(APIView):
    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        run = get_run(request, pk)
        approve = request.data.get("approved", True) is not False
        if approve:
            unfinished = run.documents.exclude(excluded=True).exclude(status=GeneratedDocument.Status.READY).exclude(approved=True).count()
            if unfinished and not request.data.get("ready_only"):
                return Response({"detail": f"{unfinished} document(s) still need attention. Approve the ready ones only, "
                                           "or fix the problems and generate again."}, status=status.HTTP_409_CONFLICT)
            run.documents.exclude(excluded=True).filter(status=GeneratedDocument.Status.READY).update(approved=True)
            run.status = GenerationRun.Status.APPROVED
            run.approved_by = request.user
            run.approved_at = timezone.now()
        else:
            run.documents.update(approved=False)
            run.status = GenerationRun.Status.DRAFT
            run.approved_by = None
            run.approved_at = None
        run.save()
        return Response(run_summary(run))


class ApproveDocumentView(APIView):
    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        doc = get_object_or_404(GeneratedDocument.objects.filter(run__project__in=visible_projects(request)), pk=pk)
        approve = request.data.get("approved", True) is not False
        if approve and doc.status == GeneratedDocument.Status.BLOCKED:
            return Response({"detail": "A blocked document cannot be approved. Fix its source information and generate again."},
                            status=status.HTTP_409_CONFLICT)
        if approve and doc.excluded:
            return Response({"detail": "This document is excluded from the batch. Include it again first."},
                            status=status.HTTP_409_CONFLICT)
        doc.approved = approve
        doc.save(update_fields=["approved", "updated_at"])
        return Response(document_brief(doc))


class ExcludeDocumentView(APIView):
    """Leaves a document out of batch print, export and approval, without
    deleting it: the resolution the discrepancy review usually calls for."""

    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        doc = get_object_or_404(GeneratedDocument.objects.filter(run__project__in=visible_projects(request)), pk=pk)
        exclude = request.data.get("excluded", True) is not False
        doc.excluded = exclude
        if exclude:
            doc.approved = False
        doc.save(update_fields=["excluded", "approved", "updated_at"])
        return Response(document_brief(doc))


class RunExportView(APIView):
    """The generated objects as a spreadsheet: one row per document, one column per field."""

    permission_classes = [CanUseStudio]

    def get(self, request, pk):
        run = get_run(request, pk)
        elements = {e["id"]: e for e in all_elements(run.template_snapshot)}
        docs = list(run.documents.exclude(excluded=True))
        ids = []
        for doc in docs:
            for eid, val in doc.values.items():
                if "text" in val and eid not in ids:
                    ids.append(eid)
        headers = ["#", "Identifier", "Document", "Status", "Problems"] + [elements.get(i, {}).get("name") or i for i in ids]
        rows = [
            [d.index, d.identity, d.title, d.get_status_display(), "; ".join(i.get("message", "") for i in d.issues)]
            + [d.values.get(i, {}).get("text", "") for i in ids]
            for d in docs
        ]
        data = build_workbook("Documents", headers, rows)
        safe = re.sub(r"[^A-Za-z0-9 _-]", "", run.project.name)[:60] or "documents"
        response = HttpResponse(io.BytesIO(data).getvalue(),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="{safe} - run {run.number}.xlsx"'
        return response


class SyncErpView(APIView):
    """Preview or apply a non-destructive sync from an uploaded source into ERP records."""

    permission_classes = [CanUseStudio]

    def post(self, request, pk):
        project = get_project(request, pk)
        source_id = request.data.get("source_id")
        target = request.data.get("target")
        mapping = request.data.get("mapping") or {}
        term_id = request.data.get("term_id")
        dry_run = bool(request.data.get("dry_run", True))

        if not isinstance(mapping, dict):
            raise ValidationError({"mapping": "Invalid column mapping."})
        source = get_object_or_404(DataSource, pk=source_id, project=project, school=project.school)
        try:
            result = erp_sync.sync_source_to_erp(
                project, request.user, source, target, mapping, term_id=term_id, dry_run=dry_run
            )
        except erp_sync.SyncError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        project.refresh_from_db()
        return Response({**result, "project": project_detail(project)})
