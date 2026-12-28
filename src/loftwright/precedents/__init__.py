"""Stage 0 Parametric Study precedents: built-vessel seed, loader, and query engine."""

from loftwright.precedents.loader import (
    PrecedentsError,
    default_dataset_path,
    default_schema_path,
    load_precedents,
    load_schema,
    validate_dataset,
)
from loftwright.precedents.models import (
    POWERBOAT_HULL_TYPES,
    VESSEL_CLASSES,
    MetricSummary,
    ParametricStudyFilter,
    ParametricStudyResult,
    PeerComparison,
    PrecedentVessel,
)
from loftwright.precedents.study import (
    classify_against_summary,
    compare_candidate,
    linear_percentile,
    run_parametric_study,
    summarize_metric,
    vessel_metrics,
)

__all__ = [
    "POWERBOAT_HULL_TYPES",
    "VESSEL_CLASSES",
    "MetricSummary",
    "ParametricStudyFilter",
    "ParametricStudyResult",
    "PeerComparison",
    "PrecedentVessel",
    "PrecedentsError",
    "classify_against_summary",
    "compare_candidate",
    "default_dataset_path",
    "default_schema_path",
    "linear_percentile",
    "load_precedents",
    "load_schema",
    "run_parametric_study",
    "summarize_metric",
    "validate_dataset",
    "vessel_metrics",
]
