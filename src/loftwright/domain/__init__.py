"""Canonical Loftwright domain contracts."""

from loftwright.domain.conventions import CANONICAL_FRAME, SI_UNITS, CoordinateFrame, Units
from loftwright.domain.geometry import GeometryArtifact
from loftwright.domain.hull import REFERENCE_39FT, HullDefinition, HullParameters
from loftwright.domain.hydrostatics import (
    FairnessDiagnostics,
    HydrostaticState,
    RunResult,
    SectionCurve,
    SectionSet,
    StabilityCurve,
    StabilityPoint,
    Waterplane,
)
from loftwright.domain.license import ORIGINAL_APACHE, SourceLicense
from loftwright.domain.revision import SCHEMA_VERSION, DesignRevision
from loftwright.domain.serialize import canonical_json, compute_sha256

__all__ = [
    "CANONICAL_FRAME",
    "ORIGINAL_APACHE",
    "REFERENCE_39FT",
    "SCHEMA_VERSION",
    "SI_UNITS",
    "CoordinateFrame",
    "DesignRevision",
    "FairnessDiagnostics",
    "GeometryArtifact",
    "HullDefinition",
    "HullParameters",
    "HydrostaticState",
    "RunResult",
    "SectionCurve",
    "SectionSet",
    "SourceLicense",
    "StabilityCurve",
    "StabilityPoint",
    "Units",
    "Waterplane",
    "canonical_json",
    "compute_sha256",
]
