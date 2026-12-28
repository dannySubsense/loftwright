"""Parametric hull generation and derived tessellation."""

from loftwright.hull.generator import (
    DEFAULT_N_POINTS_PER_HALF_STATION,
    DEFAULT_N_STATIONS,
    GeneratedHull,
    generate_hull,
)
from loftwright.hull.mesh import TriangleMesh, validate_closed_mesh

__all__ = [
    "DEFAULT_N_POINTS_PER_HALF_STATION",
    "DEFAULT_N_STATIONS",
    "GeneratedHull",
    "TriangleMesh",
    "generate_hull",
    "validate_closed_mesh",
]
