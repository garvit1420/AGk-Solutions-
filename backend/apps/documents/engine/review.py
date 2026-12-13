"""Integration point for the document discrepancy engine.

The discrepancy detection and resolution engine for generated documents is
being built separately. This module is the contract between it and the
pipeline; it deliberately contains no detection logic of its own.

A reviewer is any object with a ``name`` and a ``review(context)`` method that
returns a list of :class:`Finding`. The pipeline hands it a
:class:`ReviewContext` holding everything needed to explain a discrepancy down
to the cell it came from:

* ``sources``        every information source with all of its records; each
                     record keeps ``_row``, its row in the original document
* ``relationships``  the links the user declared between sources
* ``plan``           how those links were applied (which sources are linked
                     one-to-one, which are collections, which are unreachable)
* ``objects``        one per document: the primary record, every linked
                     record per source, collection records, link status
                     (linked / missing / ambiguous) and computed values
* ``attributes``     per object, each attribute the template used, with its
                     value, status and provenance (source, row, column)
* ``unmatched``      rows of related sources that no object linked to

For example, to find two sources disagreeing on a student's name, a reviewer
compares ``objects[i].records[a]["name"]`` with ``objects[i].records[b]["studentname"]``;
both records are already known to belong to the same student because the user
linked them.

Reviewers are registered in Django settings as dotted paths:

    DOCUMENT_DISCREPANCY_REVIEWERS = ["apps.discrepancy.documents.Reviewer"]

With none registered, the run records the review as ``not_connected`` and the
interface says the documents have not been verified for discrepancies.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from .model import Relationship, ResolvedObject, SourceTable
from .resolver import JoinPlan

logger = logging.getLogger("apps.documents")

SEVERITIES = ("blocker", "warning", "info")


@dataclass
class Evidence:
    source: str
    row: int | None
    column: str | None
    value: Any

    def as_dict(self):
        return {"source": self.source, "row": self.row, "column": self.column, "value": self.value}


@dataclass
class Finding:
    code: str
    severity: str  # blocker | warning | info
    message: str
    object_index: int | None = None  # ResolvedObject.index; None for batch-wide findings
    attribute: str | None = None
    evidence: list[Evidence] = field(default_factory=list)
    engine: str = ""

    def as_dict(self):
        return {
            "code": self.code,
            "severity": self.severity if self.severity in SEVERITIES else "warning",
            "message": self.message,
            "object_index": self.object_index,
            "attribute": self.attribute,
            "evidence": [e.as_dict() for e in self.evidence],
            "engine": self.engine,
        }


@dataclass
class ReviewContext:
    project_kind: str
    sources: dict[str, SourceTable]
    relationships: list[Relationship]
    plan: JoinPlan
    objects: list[ResolvedObject]
    attributes: dict[int, dict[str, dict]]
    unmatched: list[dict]
    options: dict = field(default_factory=dict)


class DiscrepancyReviewer(Protocol):
    name: str

    def review(self, context: ReviewContext) -> list[Finding]: ...


@dataclass
class ReviewOutcome:
    state: str  # not_connected | completed | failed
    engines: list[str]
    findings: list[Finding]
    error: str = ""

    def as_dict(self):
        return {
            "state": self.state,
            "engines": self.engines,
            "finding_count": len(self.findings),
            "batch_findings": [f.as_dict() for f in self.findings if f.object_index is None],
            "error": self.error,
        }


def run_review(context: ReviewContext, reviewers) -> ReviewOutcome:
    reviewers = list(reviewers or [])
    if not reviewers:
        return ReviewOutcome("not_connected", [], [])
    findings, names = [], []
    for reviewer in reviewers:
        name = getattr(reviewer, "name", reviewer.__class__.__name__)
        names.append(name)
        try:
            for finding in reviewer.review(context) or []:
                finding.engine = finding.engine or name
                findings.append(finding)
        except Exception as exc:  # a failing reviewer must not look like a clean review
            logger.exception("Discrepancy reviewer %s failed", name)
            return ReviewOutcome("failed", names, findings, f"{name} could not complete: {exc}")
    return ReviewOutcome("completed", names, findings)
