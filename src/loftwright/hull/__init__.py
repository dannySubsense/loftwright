"""Parametric hull generation and derived tessellation."""

from loftwright.hull.generator import (
    DEFAULT_N_POINTS_PER_HALF_STATION,
    DEFAULT_N_STATIONS,
    GeneratedHull,
    generate_hull,
)
from loftwright.hull.mesh import TriangleMesh, validate_closed_mesh
from loftwright.hull.parametric import (
    ClassicalDesign,
    PrimaryTargets,
    SacEvaluation,
    SectionalAreaCurve,
    classical_design,
    evaluate_sac,
    primary_targets,
    waterline_half_entry_angle_deg,
)

__all__ = [
    "DEFAULT_N_POINTS_PER_HALF_STATION",
    "DEFAULT_N_STATIONS",
    "ClassicalDesign",
    "GeneratedHull",
    "PrimaryTargets",
    "SacEvaluation",
    "SectionalAreaCurve",
    "TriangleMesh",
    "classical_design",
    "evaluate_sac",
    "generate_hull",
    "primary_targets",
    "validate_closed_mesh",
    "waterline_half_entry_angle_deg",
]
