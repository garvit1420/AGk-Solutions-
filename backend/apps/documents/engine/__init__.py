"""The document generation engine.

Pure Python with no Django imports, so it can be tested on plain data and reused
by any caller (the studio API, a management command, the future discrepancy
engine). The pipeline it implements:

    information sources (tables of records, each row keeping its origin)
        -> relationships chosen by the user
        -> one resolved object per record of the primary source
        -> computed attributes
        -> template field resolution
        -> generation safeguards
        -> document drafts

Nothing here guesses. Records are linked only through relationships the user
declared, a value that cannot be resolved stays unresolved and is reported,
and no value is ever invented to fill a gap.
"""

from .model import (  # noqa: F401
    Collection,
    ComputedField,
    Issue,
    Relationship,
    ResolvedObject,
    ResolvedValue,
    SourceTable,
)
from .pipeline import PipelineSpec, run_pipeline  # noqa: F401
