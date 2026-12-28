"""Canonical units and vessel coordinate frame from ADR-001.

Phase 0 hydrostatic benchmarks report angles in degrees and treat positive
trim as lowering the bow. Convert at the adapter boundary before comparing
Phase 1 results with those benchmarks. Phase 1 records keep the ADR-001
signs below and name the angle unit in every field.
"""

from __future__ import annotations

from dataclasses import dataclass

from loftwright.domain.serialize import CanonicalRecord
from loftwright.domain.validate import require_choice, require_non_empty_str


@dataclass(frozen=True)
class Units(CanonicalRecord):
    """SI unit labels used by every Phase 1 record."""

    length: str = "m"
    mass: str = "kg"
    force: str = "N"
    time: str = "s"
    angle_rad: str = "rad"
    angle_deg: str = "deg"
    density: str = "kg/m^3"
    area: str = "m^2"
    volume: str = "m^3"

    def __post_init__(self) -> None:
        expected = {
            "length": "m",
            "mass": "kg",
            "force": "N",
            "time": "s",
            "angle_rad": "rad",
            "angle_deg": "deg",
            "density": "kg/m^3",
            "area": "m^2",
            "volume": "m^3",
        }
        for name, want in expected.items():
            got = require_non_empty_str(name, getattr(self, name))
            if got != want:
                raise ValueError(f"Units.{name} must be {want!r}, got {got!r}.")
            object.__setattr__(self, name, got)


@dataclass(frozen=True)
class CoordinateFrame(CanonicalRecord):
    """Right-handed vessel frame used by every Phase 1 geometry record.

    Axes:
        +X toward the bow, +Y toward port, +Z up.

    Heel and trim:
        Positive ``heel_deg`` lowers starboard. That is a right-handed
        rotation about +X.
        Positive ``trim_deg`` raises the bow. That is a negative
        right-handed rotation about +Y.

    Origin:
        The vessel datum recorded with the design. Phase 0 fixtures use the
        aft baseline point on the centerplane.
    """

    id: str = "x_forward_y_port_z_up"
    handedness: str = "right"
    x_positive: str = "bow"
    y_positive: str = "port"
    z_positive: str = "up"
    positive_heel: str = "lowers_starboard"
    positive_trim: str = "raises_bow"
    heel_axis: str = "+X"
    trim_axis: str = "-Y"

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", require_choice("id", self.id, {"x_forward_y_port_z_up"}))
        object.__setattr__(self, "handedness", require_choice("handedness", self.handedness, {"right"}))
        object.__setattr__(self, "x_positive", require_choice("x_positive", self.x_positive, {"bow"}))
        object.__setattr__(self, "y_positive", require_choice("y_positive", self.y_positive, {"port"}))
        object.__setattr__(self, "z_positive", require_choice("z_positive", self.z_positive, {"up"}))
        object.__setattr__(
            self,
            "positive_heel",
            require_choice("positive_heel", self.positive_heel, {"lowers_starboard"}),
        )
        object.__setattr__(
            self,
            "positive_trim",
            require_choice("positive_trim", self.positive_trim, {"raises_bow"}),
        )
        object.__setattr__(self, "heel_axis", require_choice("heel_axis", self.heel_axis, {"+X"}))
        object.__setattr__(self, "trim_axis", require_choice("trim_axis", self.trim_axis, {"-Y"}))


SI_UNITS = Units()
CANONICAL_FRAME = CoordinateFrame()
