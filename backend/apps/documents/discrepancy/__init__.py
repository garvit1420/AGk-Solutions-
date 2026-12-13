"""The built-in discrepancy engine: implementations of the
``DiscrepancyReviewer`` contract declared in ``engine/review.py``.

Every reviewer here is generic and data-driven — structural consistency,
cross-source agreement, relationship health, and statistics calibrated off
the batch itself. None hardcodes a business threshold (no "age between 5
and 25"); that kind of fixed rule list was tried before and dropped.

Run on demand (a "Run discrepancy check" action), never as a side effect of
generation — see ``services.run_discrepancy_check``.
"""

from .cross_source import CrossSourceReviewer
from .relationship import RelationshipHealthReviewer
from .statistics import StatisticalOutlierReviewer
from .structural import StructuralReviewer


def built_in_reviewers():
    return [StructuralReviewer(), CrossSourceReviewer(), RelationshipHealthReviewer(), StatisticalOutlierReviewer()]
