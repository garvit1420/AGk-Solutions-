"""Django glue around the engine: storing sources and assets, building the
pipeline specification from a project, and persisting generation runs."""

from __future__ import annotations

import hashlib
import logging
from collections import defaultdict
from decimal import Decimal
from itertools import combinations

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.academics.models import ExamScheme, GradeScale
from apps.core.settings_registry import get_setting

from .engine.template import all_elements, sides
from .engine import ComputedField, PipelineSpec, Relationship, SourceTable, run_pipeline
from .engine.keys import normalise_key
from .engine.model import Column
from .models import DataSource, DocumentAsset, DocumentProject, GeneratedDocument, GenerationRun
from .sources import SourceError, extractor_for
from .sources.base import profile_columns
from .sources.images import normalise_image
from .sources.school import extract_school_dataset

logger = logging.getLogger("apps.documents")

RUNS_KEPT = 5
MAX_SOURCE_BYTES = 25 * 1024 * 1024
MAX_ARCHIVE_BYTES = 150 * 1024 * 1024


# -- assets ---------------------------------------------------------------------

def save_asset(project, data: bytes, name: str, kind=DocumentAsset.Kind.IMAGE, source=None, raw=False):
    """Validates, re-encodes and stores an image; returns the asset."""
    content, content_type, width, height = normalise_image(data, max_side=3200 if raw else 1400)
    extension = "png" if content_type == "image/png" else "jpg"
    asset = DocumentAsset(school=project.school, project=project, source=source, kind=kind, original_name=name[:255],
                          content_type=content_type, width=width, height=height)
    asset.file.save(f"{hashlib.sha256(content).hexdigest()[:16]}.{extension}", ContentFile(content), save=False)
    asset.save()
    return asset


def touch(project, user=None, **fields):
    """Records a change: every saved change raises the revision so drafts can tell they are stale."""
    for key, value in fields.items():
        setattr(project, key, value)
    project.revision = F("revision") + 1
    project.updated_by = user
    project.save()
    project.refresh_from_db(fields=["revision", "updated_at"])


# -- sources --------------------------------------------------------------------

def _apply_extraction(source, extraction):
    source.columns = extraction.columns
    source.records = extraction.records
    source.record_count = len(extraction.records)
    source.extractor = extraction.extractor
    source.status = DataSource.Status.READY
    source.message = extraction.message[:500]
    source.extracted_at = timezone.now()
    meta = {k: v for k, v in extraction.meta.items() if k in (
        "sheet_names", "sheet", "header_row", "describe", "keep_serial_rows", "skipped_rows", "skipped_count", "pages", "methods")}
    source.options = {**source.options, **meta}


def ingest_upload(project, files, user, options=None, source=None, name=None):
    """Extracts one source from uploaded file(s). Replaces ``source`` in place if given,
    keeping its id, so relationships and bindings carry over to the new file."""
    options = dict(options or {})
    if source is not None:
        options = {**{k: v for k, v in source.options.items() if k in ("sheet", "header_row", "keep_serial_rows")}, **options}
    first = files[0]
    total = sum(f.size for f in files)
    is_archive = first.name.lower().endswith(".zip") or len(files) > 1
    if total > (MAX_ARCHIVE_BYTES if is_archive else MAX_SOURCE_BYTES):
        raise SourceError(f"The upload is too large. The maximum is {(MAX_ARCHIVE_BYTES if is_archive else MAX_SOURCE_BYTES) // (1024 * 1024)} MB.")
    extractor = extractor_for(first.name)
    if len(files) > 1 and extractor.kind != "photos":
        raise SourceError("Upload several files at once only for photographs. Add other files one at a time.")

    with transaction.atomic():
        if source is None:
            source = DataSource(school=project.school, project=project, kind=extractor.kind, uploaded_by=user,
                                name=(name or _source_name(first.name, len(files)))[:160])
            source.save()
        else:
            source.kind = extractor.kind
            source.uploaded_by = user
        old_assets = list(source.assets.values_list("pk", flat=True))

        def save_image(filename, data, raw=False):
            return save_asset(project, data, filename, DocumentAsset.Kind.PHOTO, source=source, raw=raw).pk

        try:
            extraction = extractor.extract(files, options, save_image)
        except SourceError as exc:
            if source.record_count:  # a failed re-upload leaves the previous data in place
                raise
            source.status = DataSource.Status.UNSUPPORTED if exc.__class__.__name__ == "UnsupportedSource" else DataSource.Status.FAILED
            source.message = str(exc)[:500]
            source.original_filename = first.name[:255]
            source.extractor = extractor.name
            source.save()
            touch(project, user)
            return source
        _apply_extraction(source, extraction)
        source.original_filename = (first.name if len(files) == 1 else f"{len(files)} files")[:255]
        if len(files) == 1:
            first.seek(0)
            data = first.read()
            source.file_sha256 = hashlib.sha256(data).hexdigest()
            if extractor.kind != "photos":
                source.stored_file.save(first.name, ContentFile(data), save=False)
        source.save()
        DocumentAsset.objects.filter(pk__in=old_assets).delete()
        if project.primary_source_id is None and extractor.kind != "photos":
            project.primary_source = source
        touch(project, user)
    return source


def _source_name(filename, count):
    if count > 1:
        return "Photographs"
    stem = filename.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return stem.replace("_", " ").replace("-", " ").strip().title() or "Source"


def ingest_school(project, user, dataset, params, source=None):
    extraction = extract_school_dataset(project.school, user, dataset, params)
    with transaction.atomic():
        if source is None:
            source = DataSource(school=project.school, project=project, kind=DataSource.Kind.SCHOOL, uploaded_by=user,
                                name=extraction.meta.get("describe", dataset)[:160])
        source.options = {"dataset": dataset, "params": params}
        _apply_extraction(source, extraction)
        source.original_filename = ""
        source.save()
        if project.primary_source_id is None:
            project.primary_source = source
        touch(project, user)
    return source


def re_extract(project, source, user, options):
    """Reads a stored spreadsheet again with a different sheet or heading row."""
    if not source.stored_file:
        raise SourceError("The original file is not stored, so it cannot be read again. Upload it again instead.")
    with source.stored_file.open("rb") as handle:
        data = handle.read()
    upload = SimpleUploadedFile(source.original_filename or "source.xlsx", data)
    return ingest_upload(project, [upload], user, options, source=source)


def update_source_cell(project, source, user, row, column, value):
    """Edits one cell of an already-extracted source, in place."""
    col = next((c for c in source.columns if c["key"] == column), None)
    if col is None:
        raise SourceError(f"The column “{column}” does not exist in this source.")
    if col.get("kind") == "image":
        raise SourceError("A photo cannot be edited as text.")
    record = next((r for r in source.records if r.get("_row") == row), None)
    if record is None:
        raise SourceError(f"Row {row} does not exist in this source.")
    record[column] = value
    source.columns = profile_columns(
        [c["key"] for c in source.columns],
        [c.get("label", c["key"]) for c in source.columns],
        source.records,
    )
    source.save(update_fields=["records", "columns", "updated_at"])
    touch(project, user)
    return source


def delete_source_rows(project, source, user, row_numbers):
    """Drops the chosen records by their row number and recounts the columns."""
    drop = set(row_numbers)
    source.records = [r for r in source.records if r.get("_row") not in drop]
    source.columns = profile_columns(
        [c["key"] for c in source.columns],
        [c.get("label", c["key"]) for c in source.columns],
        source.records,
    )
    source.record_count = len(source.records)
    source.save(update_fields=["records", "columns", "record_count", "updated_at"])
    touch(project, user)
    return source


# -- specification ------------------------------------------------------------------

def source_tables(project):
    tables = {}
    for s in project.sources.filter(status=DataSource.Status.READY):
        tables[str(s.pk)] = SourceTable(
            id=str(s.pk), name=s.name,
            columns=[Column(c["key"], c.get("label", c["key"]), c.get("kind", "text")) for c in s.columns],
            records=s.records,
        )
    return tables


def school_grade_bands(school):
    scale = GradeScale.objects.filter(school=school, is_default=True).first() or GradeScale.objects.filter(school=school).first()
    if scale is None:
        return []
    return [(band.min_percent, band.grade) for band in scale.bands.all()]


def school_pass_percent(school):
    scheme = ExamScheme.objects.filter(school=school, academic_year__is_current=True, is_active=True).first()
    return scheme.passing_percent if scheme else Decimal(str(get_setting(school, "result.passing_percentage")))


def build_spec(project, sources=None):
    relationships = [
        Relationship(
            id=str(r.get("id")), left_source=str(r.get("left", {}).get("source")), left_column=r.get("left", {}).get("column", ""),
            right_source=str(r.get("right", {}).get("source")), right_column=r.get("right", {}).get("column", ""),
            cardinality=r.get("cardinality", "one"), match=r.get("match", "normalized"),
        )
        for r in project.relationships or []
    ]
    computed = [
        ComputedField(id=str(c.get("id")), label=c.get("label", ""), op=c.get("op", ""), inputs=list(c.get("inputs") or []),
                      params=dict(c.get("params") or {}))
        for c in project.computed_fields or []
    ]
    return PipelineSpec(
        sources=sources if sources is not None else source_tables(project),
        primary=str(project.primary_source_id) if project.primary_source_id else None,
        relationships=relationships,
        computed=computed,
        template=project.template or {},
        identity_column=project.identity_column or None,
        title_ref=project.title_ref or None,
        grade_bands=school_grade_bands(project.school),
        pass_percent=school_pass_percent(project.school),
        today=timezone.localdate(),
        project_kind=project.kind,
    )


def reviewers():
    """Discrepancy reviewers registered in settings (see engine/review.py)."""
    out = []
    for path in getattr(settings, "DOCUMENT_DISCREPANCY_REVIEWERS", []):
        out.append(import_string(path)())
    return out


class RunStale(Exception):
    """The project changed since this run was generated; generate again first."""


def run_discrepancy_check(run, user=None):
    """Runs the built-in discrepancy engine (plus any school-specific reviewers)
    against an already-generated run, and updates it in place: no new
    GenerationRun or GeneratedDocument rows. Triggered on demand only — never
    a side effect of ``generate()`` — so a plain "Generate" stays as fast as
    it is today."""
    from .discrepancy import built_in_reviewers

    project = run.project
    if run.project_revision != project.revision:
        raise RunStale("The design or information has changed since this run. Generate again first.")
    sources = source_tables(project)
    spec = build_spec(project, sources)
    result = run_pipeline(spec, built_in_reviewers() + reviewers())
    if not result.generated:
        return result
    by_index = {d.index: d for d in result.drafts}
    docs = list(run.documents.all())
    for doc in docs:
        draft = by_index.get(doc.index)
        if draft is None:
            continue
        doc.findings = [f.as_dict() for f in draft.findings]
        doc.status = draft.status
    GeneratedDocument.objects.bulk_update(docs, ["findings", "status"], batch_size=500)
    run.review = result.review.as_dict()
    run.save(update_fields=["review", "updated_at"])
    return result


# -- readiness ------------------------------------------------------------------------

def readiness(project):
    """Everything the builder shows before generation: configuration problems,
    mapping completeness and how well each relationship matches records."""
    sources = source_tables(project)
    spec = build_spec(project, sources)
    result = run_pipeline(spec, dry_run=True)
    plan = result.plan

    link_stats = []
    for step in plan.steps:
        counts = defaultdict(int)
        for draft in result.drafts:
            link = draft.links.get(step.far_source)
            counts[link["status"] if link else "unreachable"] += 1
            if link and link["status"] == "collection":
                counts["records"] += len(link["rows"])
                if not link["rows"]:
                    counts["empty"] += 1
        unmatched = next((u for u in result.unmatched if u["source"] == step.far_source), None)
        link_stats.append({
            "relationship": step.relationship.id,
            "far_source": step.far_source,
            "cardinality": step.cardinality,
            "linked": counts["linked"], "missing": counts["missing"], "ambiguous": counts["ambiguous"],
            "collection": counts["collection"], "collection_records": counts["records"], "collection_empty": counts["empty"],
            "unreachable": counts["unreachable"],
            "unmatched_rows": unmatched["count"] if unmatched else 0,
            "unmatched_sample": unmatched["rows"][:10] if unmatched else [],
        })
    identity_issues = defaultdict(int)
    for draft in result.drafts:
        for issue in draft.issues:
            if issue.code in ("identity_missing", "identity_duplicate"):
                identity_issues[issue.code] += 1
    return {
        "revision": project.revision,
        "primary_source": spec.primary,
        "identity_column": plan.identity_column,
        "objects": len(result.drafts),
        "blocked_objects": sum(1 for d in result.drafts if d.status == "blocked"),
        "identity": dict(identity_issues),
        "config_issues": [i.as_dict() for i in result.config_issues],
        "can_generate": result.can_generate and bool(result.drafts),
        "completeness": result.completeness,
        "reachable": sorted(plan.reachable),
        "collections": sorted(plan.collections),
        "links": link_stats,
        "suggestions": suggest_relationships(sources, project.relationships or []),
        "review_connected": bool(getattr(settings, "DOCUMENT_DISCREPANCY_REVIEWERS", [])),
    }


def suggest_relationships(sources, existing):
    """Column pairs in different sources that share many values. Only ever offered
    to the user as suggestions: nothing is linked until they confirm it."""
    taken = {
        frozenset([(str(r["left"]["source"]), r["left"]["column"]), (str(r["right"]["source"]), r["right"]["column"])])
        for r in existing if r.get("left") and r.get("right")
    }
    # Sources already joined, directly or through others, need no further link.
    group = {sid: sid for sid in sources}

    def root(sid):
        while group.get(sid, sid) != sid:
            sid = group[sid]
        return sid

    for r in existing:
        if r.get("left") and r.get("right"):
            group[root(str(r["left"]["source"]))] = root(str(r["right"]["source"]))
    values = {}
    for sid, table in sources.items():
        for col in table.columns[:60]:
            if col.kind in ("image", "empty"):
                continue
            keys = {normalise_key(r.get(col.key)) for r in table.records}
            keys.discard(None)
            if len(keys) >= 2:
                values[(sid, col.key)] = keys
    out = []
    for (a, b) in combinations(sorted(sources), 2):
        if root(a) == root(b):
            continue
        best = None
        for (sa, ca), va in values.items():
            if sa != a:
                continue
            for (sb, cb), vb in values.items():
                if sb != b:
                    continue
                shared = len(va & vb)
                smaller = min(len(va), len(vb))
                if shared < 2 or shared / smaller < 0.5:
                    continue
                score = shared / smaller + (0.2 if len(va) == len(sources[a].records) else 0)
                if frozenset([(a, ca), (b, cb)]) in taken:
                    continue
                if best is None or score > best[0]:
                    best = (score, ca, cb, shared)
        if best:
            out.append({"left": {"source": a, "column": best[1]}, "right": {"source": b, "column": best[2]},
                        "shared": best[3]})
    return out[:10]


def preview(project, template, index):
    """One object rendered with a template that may not be saved yet."""
    spec = build_spec(project)
    if template is not None:
        spec.template = template
    result = run_pipeline(spec, preview_index=index)
    primary = spec.sources.get(spec.primary or "")
    total = len(primary.records) if primary else 0
    draft = result.drafts[0] if result.drafts else None
    return {
        "total": total,
        "index": index,
        "draft": None if draft is None else {
            "index": draft.index, "identity": draft.identity, "title": draft.title, "status": draft.status,
            "values": draft.values, "issues": [i.as_dict() for i in draft.issues], "attributes": draft.attributes,
        },
    }


# -- generation -------------------------------------------------------------------------

def generate(project, user):
    sources = source_tables(project)
    spec = build_spec(project, sources)
    result = run_pipeline(spec, reviewers())
    if not result.generated:
        return None, result
    with transaction.atomic():
        number = (project.runs.aggregate(n=Max("number"))["n"] or 0) + 1
        run = GenerationRun.objects.create(
            school=project.school, project=project, number=number, project_revision=project.revision,
            template_snapshot=project.template,
            source_snapshot=[
                {"id": s.pk, "name": s.name, "kind": s.kind, "file": s.original_filename, "records": s.record_count,
                 "sha256": s.file_sha256, "extracted_at": s.extracted_at.isoformat() if s.extracted_at else None}
                for s in project.sources.all()
            ],
            summary=result.summary(), unmatched=result.unmatched,
            config_issues=[i.as_dict() for i in result.config_issues],
            review=result.review.as_dict() if result.review else {"state": "not_connected"},
            created_by=user,
        )
        GeneratedDocument.objects.bulk_create([
            GeneratedDocument(
                school=project.school, run=run, index=d.index, identity=str(d.identity)[:200], title=d.title[:255],
                primary_row=d.primary_row, status=d.status, values=d.values, issues=[i.as_dict() for i in d.issues],
                findings=[f.as_dict() for f in d.findings], attributes=d.attributes, links=d.links,
            )
            for d in result.drafts
        ], batch_size=500)
        stale = list(project.runs.order_by("-number").values_list("pk", flat=True)[RUNS_KEPT:])
        GenerationRun.objects.filter(pk__in=stale, status=GenerationRun.Status.DRAFT).delete()
        DocumentProject.objects.filter(pk=project.pk).update(updated_at=timezone.now())
    return run, result


def duplicate_project(project, user):
    """A copy of the workspace: template, sources (with their records and photos),
    relationships and computed fields. Generated runs are not copied."""
    with transaction.atomic():
        copy = DocumentProject.objects.create(
            school=project.school, name=f"{project.name} (copy)"[:160], kind=project.kind, template=project.template,
            template_origin=project.template_origin, identity_column=project.identity_column, title_ref=project.title_ref,
            relationships=project.relationships, computed_fields=project.computed_fields, settings=project.settings,
            created_by=user, updated_by=user,
        )
        source_map, asset_map = {}, {}
        for asset in project.assets.filter(source__isnull=True):
            asset_map[asset.pk] = _copy_asset(asset, copy, None).pk
        for src in project.sources.all():
            new = DataSource.objects.create(
                school=project.school, project=copy, name=src.name, kind=src.kind, status=src.status, message=src.message,
                original_filename=src.original_filename, file_sha256=src.file_sha256, extractor=src.extractor,
                options=src.options, columns=src.columns, records=src.records, record_count=src.record_count,
                extracted_at=src.extracted_at, uploaded_by=src.uploaded_by,
            )
            if src.stored_file:
                with src.stored_file.open("rb") as fh:
                    new.stored_file.save(src.original_filename or "source", ContentFile(fh.read()), save=True)
            remap = {}
            for asset in src.assets.all():
                remap[f"asset:{asset.pk}"] = f"asset:{_copy_asset(asset, copy, new).pk}"
            if remap:
                new.records = [{k: remap.get(v, v) if isinstance(v, str) else v for k, v in r.items()} for r in new.records]
                new.save(update_fields=["records"])
            source_map[str(src.pk)] = str(new.pk)
        copy.primary_source_id = int(source_map[str(project.primary_source_id)]) if project.primary_source_id and str(project.primary_source_id) in source_map else None
        copy.template = remap_template(project.template, source_map, asset_map)
        copy.relationships = [
            {**r, "left": {**r["left"], "source": source_map.get(str(r["left"]["source"]), r["left"]["source"])},
             "right": {**r["right"], "source": source_map.get(str(r["right"]["source"]), r["right"]["source"])}}
            for r in project.relationships or [] if r.get("left") and r.get("right")
        ]
        copy.computed_fields = [
            {**c, "inputs": [_remap_ref(i, source_map) for i in c.get("inputs", [])],
             "params": {**c.get("params", {}), **({"source": source_map.get(str(c["params"]["source"]), c["params"]["source"])}
                                                  if c.get("params", {}).get("source") else {}),
                        **({"max_ref": _remap_ref(c["params"]["max_ref"], source_map)} if c.get("params", {}).get("max_ref") else {})}}
            for c in project.computed_fields or []
        ]
        copy.title_ref = _remap_ref(project.title_ref, source_map) if project.title_ref else ""
        copy.save()
    return copy


def _copy_asset(asset, project, source):
    new = DocumentAsset(school=asset.school, project=project, source=source, kind=asset.kind,
                        original_name=asset.original_name, content_type=asset.content_type, width=asset.width,
                        height=asset.height)
    with asset.file.open("rb") as fh:
        new.file.save(asset.file.name.rsplit("/", 1)[-1], ContentFile(fh.read()), save=False)
    new.save()
    return new


def _remap_ref(ref, source_map):
    if not ref or "." not in ref:
        return ref
    head, _, tail = ref.partition(".")
    return f"{source_map[head]}.{tail}" if head in source_map else ref


def remap_template(template, source_map, asset_map):
    import copy as _copy

    t = _copy.deepcopy(template or {})
    for side in sides(t):
        if side.get("backgroundAsset") in asset_map:
            side["backgroundAsset"] = asset_map[side["backgroundAsset"]]
    for el in all_elements(t):
        if el.get("bind"):
            el["bind"] = _remap_ref(el["bind"], source_map)
        if el.get("tokens"):
            el["tokens"] = {k: _remap_ref(v, source_map) for k, v in el["tokens"].items()}
        src = el.get("src") or {}
        if src.get("asset") in asset_map:
            src["asset"] = asset_map[src["asset"]]
        table = el.get("table") or {}
        coll = table.get("collection") or {}
        if coll.get("source") is not None and str(coll["source"]) in source_map:
            coll["source"] = source_map[str(coll["source"])]
        for row in table.get("rows", []):
            for cell in row.get("cells", []):
                if cell.get("bind"):
                    cell["bind"] = _remap_ref(cell["bind"], source_map)
    return t


def template_asset_ids(template):
    ids = set()
    for side in sides(template):
        if side.get("backgroundAsset"):
            ids.add(side["backgroundAsset"])
    for el in all_elements(template):
        src = el.get("src") or {}
        if src.get("asset"):
            ids.add(src["asset"])
    return ids
