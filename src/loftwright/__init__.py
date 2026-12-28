"""Loftwright: independent ship hull development software for Rhino 3D.

Canonical conventions (ADR-001):
- SI units: metres, kilograms, newtons. Angles appear only in fields whose
  names end in ``_deg`` or ``_rad``.
- Right-handed vessel frame: +X toward the bow, +Y toward port, +Z up.
- Positive heel lowers starboard (right-handed rotation about +X).
- Positive trim raises the bow (negative right-handed rotation about +Y).
"""

from loftwright.domain import (
    CANONICAL_FRAME,
    SI_UNITS,
    CoordinateFrame,
    DesignRevision,
    FairnessDiagnostics,
    GeometryArtifact,
    HullDefinition,
    HullParameters,
    HydrostaticState,
    RunResult,
    SectionCurve,
    SectionSet,
    SourceLicense,
    StabilityCurve,
    Units,
    Waterplane,
)
from loftwright.hull.generator import generate_hull
from loftwright.hydrostatics.solver import compute_hydrostatics
from loftwright.pipeline import build_hull_revision
from loftwright.revisions import (
    RevisionExistsError,
    RevisionIntegrityError,
    RevisionNotFoundError,
    RevisionStore,
    UnsafeRevisionIdError,
)

__all__ = [
    "CANONICAL_FRAME",
    "SI_UNITS",
    "CoordinateFrame",
    "DesignRevision",
    "FairnessDiagnostics",
    "GeometryArtifact",
    "HullDefinition",
    "HullParameters",
    "HydrostaticState",
    "RevisionExistsError",
    "RevisionIntegrityError",
    "RevisionNotFoundError",
    "RevisionStore",
    "RunResult",
    "SectionCurve",
    "SectionSet",
    "SourceLicense",
    "StabilityCurve",
    "Units",
    "UnsafeRevisionIdError",
    "Waterplane",
    "build_hull_revision",
    "compute_hydrostatics",
    "generate_hull",
]

__version__ = "0.1.0"
