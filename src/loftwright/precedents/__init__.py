"""Stage 0 Parametric Study precedents: built-vessel peers and quantile summaries."""

from loftwright.precedents.loader import (
    PrecedentDatasetError,
    default_dataset_path,
    default_schema_path,
    load_precedents,
    validate_dataset,
)
from loftwright.precedents.models import (
    POWERBOAT_HULL_TYPES,
    SCHEMA_VERSION,
    VESSEL_CLASSES,
    MetricSummary,
    ParametricStudyFilter,
    ParametricStudyResult,
    PeerComparison,
    PrecedentVessel,
)
from loftwright.precedents.study import (
    compare_candidate,
    run_parametric_study,
    summarize_values,
    vessel_metrics,
)

__all__ = [
    "POWERBOAT_HULL_TYPES",
    "SCHEMA_VERSION",
    "VESSEL_CLASSES",
    "MetricSummary",
    "ParametricStudyFilter",
    "ParametricStudyResult",
    "PeerComparison",
    "PrecedentDatasetError",
    "PrecedentVessel",
    "compare_candidate",
    "default_dataset_path",
    "default_schema_path",
    "load_precedents",
    "run_parametric_study",
    "summarize_values",
    "validate_dataset",
    "vessel_metrics",
]
