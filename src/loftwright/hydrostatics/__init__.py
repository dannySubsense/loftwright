"""Clean-room closed-mesh hydrostatics, yacht design ratios, and GZ stability."""

from loftwright.hydrostatics.ratios import YachtRatios, compute_yacht_ratios
from loftwright.hydrostatics.solver import HydrostaticsError, compute_hydrostatics
from loftwright.hydrostatics.stability import (
    MassProperties,
    StabilityCurveResult,
    StabilityError,
    StabilityPoint,
    compute_stability_curve,
    solve_equilibrium,
)

__all__ = [
    "HydrostaticsError",
    "MassProperties",
    "StabilityCurveResult",
    "StabilityError",
    "StabilityPoint",
    "YachtRatios",
    "compute_hydrostatics",
    "compute_stability_curve",
    "compute_yacht_ratios",
    "solve_equilibrium",
]
