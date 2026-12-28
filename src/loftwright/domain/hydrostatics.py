"""Hydrostatic, section, fairness, and run-result records."""

from __future__ import annotations

from dataclasses import dataclass

from loftwright.domain.serialize import CanonicalRecord
from loftwright.domain.validate import (
    require_choice,
    require_finite,
    require_id,
    require_non_empty_str,
    require_non_negative,
    require_positive,
    require_utc,
    require_vec3,
)

SECTION_KINDS = frozenset({"station", "waterline", "buttock"})
RUN_STATUSES = frozenset({"ok", "rejected", "error"})
WATERPLANE_DEFINITION = (
    "Canonical ADR-001 waterplane: SI metres; +X bow, +Y port, +Z up; "
    "positive heel_deg lowers starboard (right-handed rotation about +X); "
    "positive trim_deg raises the bow (negative right-handed rotation about +Y); "
    "submerged half-space is n·p <= d. Phase 0 benchmarks use the opposite "
    "trim sign and must be converted at the adapter boundary."
)


def _coeff(name: str, value: object) -> float:
    number = require_finite(name, value)
    if number <= 0.0 or number > 1.0:
        raise ValueError(f"{name} must be in (0, 1], got {number}.")
    return number


@dataclass(frozen=True)
class Waterplane(CanonicalRecord):
    """Posed free surface in the canonical vessel frame.

    ``heel_deg`` and ``trim_deg`` use ADR-001 signs: positive heel lowers
    starboard; positive trim raises the bow. ``waterline_z_m`` is the
    intersection of the undisturbed plane with the Z axis at zero heel and
    trim, measured in the vessel frame.
    """

    waterline_z_m: float
    heel_deg: float = 0.0
    trim_deg: float = 0.0
    definition: str = WATERPLANE_DEFINITION

    def __post_init__(self) -> None:
        object.__setattr__(self, "waterline_z_m", require_finite("waterline_z_m", self.waterline_z_m))
        object.__setattr__(self, "heel_deg", require_finite("heel_deg", self.heel_deg))
        object.__setattr__(self, "trim_deg", require_finite("trim_deg", self.trim_deg))
        object.__setattr__(self, "definition", require_non_empty_str("definition", self.definition))
        if abs(self.heel_deg) > 180.0:
            raise ValueError(f"heel_deg must be in [-180, 180], got {self.heel_deg}.")
        if abs(self.trim_deg) > 90.0:
            raise ValueError(f"trim_deg must be in [-90, 90], got {self.trim_deg}.")


@dataclass(frozen=True)
class HydrostaticState(CanonicalRecord):
    """One hydrostatic solution in SI units and ADR-001 heel/trim signs.

    ``lcb_m``, ``tcb_m``, ``vcb_m`` and ``lcf_m`` are metres in the vessel
    frame. ``bmt_m`` / ``bml_m`` are metacentric radii; ``kmt_m`` / ``kml_m``
    are heights of the metacentre above the keel datum. Form coefficients
    ``cb``, ``cp``, ``cm`` and ``cwp`` are dimensionless.
    """

    displacement_m3: float
    displacement_kg: float
    rho_kg_m3: float
    lcb_m: float
    tcb_m: float
    vcb_m: float
    waterplane_area_m2: float
    lcf_m: float
    bmt_m: float
    bml_m: float
    kmt_m: float
    kml_m: float
    cb: float
    cp: float
    cm: float
    cwp: float
    heel_deg: float
    trim_deg: float
    waterline_z_m: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "displacement_m3", require_positive("displacement_m3", self.displacement_m3))
        object.__setattr__(self, "displacement_kg", require_positive("displacement_kg", self.displacement_kg))
        object.__setattr__(self, "rho_kg_m3", require_positive("rho_kg_m3", self.rho_kg_m3))
        object.__setattr__(self, "lcb_m", require_finite("lcb_m", self.lcb_m))
        object.__setattr__(self, "tcb_m", require_finite("tcb_m", self.tcb_m))
        object.__setattr__(self, "vcb_m", require_finite("vcb_m", self.vcb_m))
        object.__setattr__(
            self, "waterplane_area_m2", require_non_negative("waterplane_area_m2", self.waterplane_area_m2)
        )
        object.__setattr__(self, "lcf_m", require_finite("lcf_m", self.lcf_m))
        object.__setattr__(self, "bmt_m", require_finite("bmt_m", self.bmt_m))
        object.__setattr__(self, "bml_m", require_finite("bml_m", self.bml_m))
        object.__setattr__(self, "kmt_m", require_finite("kmt_m", self.kmt_m))
        object.__setattr__(self, "kml_m", require_finite("kml_m", self.kml_m))
        object.__setattr__(self, "cb", _coeff("cb", self.cb))
        object.__setattr__(self, "cp", _coeff("cp", self.cp))
        object.__setattr__(self, "cm", _coeff("cm", self.cm))
        object.__setattr__(self, "cwp", _coeff("cwp", self.cwp))
        object.__setattr__(self, "heel_deg", require_finite("heel_deg", self.heel_deg))
        object.__setattr__(self, "trim_deg", require_finite("trim_deg", self.trim_deg))
        object.__setattr__(self, "waterline_z_m", require_finite("waterline_z_m", self.waterline_z_m))
        expected_kg = self.displacement_m3 * self.rho_kg_m3
        if abs(self.displacement_kg - expected_kg) > 1e-6 * max(1.0, abs(expected_kg)):
            raise ValueError(
                "displacement_kg must equal displacement_m3 * rho_kg_m3 "
                f"({expected_kg}), got {self.displacement_kg}."
            )


@dataclass(frozen=True)
class StabilityPoint(CanonicalRecord):
    """One heel station on a righting-arm curve. ``gz_m`` is metres."""

    heel_deg: float
    gz_m: float
    trim_deg: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "heel_deg", require_finite("heel_deg", self.heel_deg))
        object.__setattr__(self, "gz_m", require_finite("gz_m", self.gz_m))
        object.__setattr__(self, "trim_deg", require_finite("trim_deg", self.trim_deg))


@dataclass(frozen=True)
class StabilityCurve(CanonicalRecord):
    """Righting-arm curve at constant displacement.

    Heel uses ADR-001 signs. Points must be strictly increasing in heel_deg.
    """

    points: tuple[StabilityPoint, ...]
    displacement_kg: float
    rho_kg_m3: float
    waterline_z_m: float

    def __post_init__(self) -> None:
        if not isinstance(self.points, tuple) or len(self.points) < 2:
            raise ValueError("StabilityCurve.points must contain at least two samples.")
        cleaned: list[StabilityPoint] = []
        previous: float | None = None
        for index, point in enumerate(self.points):
            if not isinstance(point, StabilityPoint):
                raise ValueError(f"points[{index}] must be a StabilityPoint.")
            if previous is not None and point.heel_deg <= previous:
                raise ValueError("StabilityCurve heel_deg values must be strictly increasing.")
            previous = point.heel_deg
            cleaned.append(point)
        object.__setattr__(self, "points", tuple(cleaned))
        object.__setattr__(self, "displacement_kg", require_positive("displacement_kg", self.displacement_kg))
        object.__setattr__(self, "rho_kg_m3", require_positive("rho_kg_m3", self.rho_kg_m3))
        object.__setattr__(self, "waterline_z_m", require_finite("waterline_z_m", self.waterline_z_m))


@dataclass(frozen=True)
class SectionCurve(CanonicalRecord):
    """One station, waterline, or buttock polyline in the vessel frame.

    ``offset_m`` is X for a station, Z for a waterline, and Y for a buttock.
    Each point is an (x, y, z) triple in metres.
    """

    kind: str
    offset_m: float
    points: tuple[tuple[float, float, float], ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", require_choice("kind", self.kind, SECTION_KINDS))
        object.__setattr__(self, "offset_m", require_finite("offset_m", self.offset_m))
        if not isinstance(self.points, tuple) or len(self.points) < 2:
            raise ValueError("SectionCurve.points must contain at least two vertices.")
        object.__setattr__(
            self,
            "points",
            tuple(require_vec3(f"points[{i}]", point) for i, point in enumerate(self.points)),
        )


@dataclass(frozen=True)
class SectionSet(CanonicalRecord):
    """Stations, waterlines, and buttocks for one hull revision."""

    stations: tuple[SectionCurve, ...]
    waterlines: tuple[SectionCurve, ...]
    buttocks: tuple[SectionCurve, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "stations", _curves("stations", self.stations, "station"))
        object.__setattr__(self, "waterlines", _curves("waterlines", self.waterlines, "waterline"))
        object.__setattr__(self, "buttocks", _curves("buttocks", self.buttocks, "buttock"))


def _curves(name: str, curves: object, kind: str) -> tuple[SectionCurve, ...]:
    if not isinstance(curves, tuple):
        raise ValueError(f"{name} must be a tuple of SectionCurve records.")
    out: list[SectionCurve] = []
    for index, curve in enumerate(curves):
        if not isinstance(curve, SectionCurve):
            raise ValueError(f"{name}[{index}] must be a SectionCurve.")
        if curve.kind != kind:
            raise ValueError(f"{name}[{index}] kind must be {kind!r}, got {curve.kind!r}.")
        out.append(curve)
    return tuple(out)


@dataclass(frozen=True)
class FairnessDiagnostics(CanonicalRecord):
    """Curvature summary for a faired hull surface.

    Curvature is stored in 1/m. ``max_abs_curvature_1_m`` and
    ``rms_curvature_1_m`` are non-negative. ``inflection_count`` is a
    non-negative integer.
    """

    max_abs_curvature_1_m: float
    rms_curvature_1_m: float
    inflection_count: int
    notes: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "max_abs_curvature_1_m",
            require_non_negative("max_abs_curvature_1_m", self.max_abs_curvature_1_m),
        )
        object.__setattr__(
            self,
            "rms_curvature_1_m",
            require_non_negative("rms_curvature_1_m", self.rms_curvature_1_m),
        )
        if isinstance(self.inflection_count, bool) or not isinstance(self.inflection_count, int):
            raise ValueError("inflection_count must be an integer.")
        if self.inflection_count < 0:
            raise ValueError(f"inflection_count must be non-negative, got {self.inflection_count}.")
        if not isinstance(self.notes, str) or "\x00" in self.notes:
            raise ValueError("notes must be a string without NUL bytes.")
        if self.rms_curvature_1_m > self.max_abs_curvature_1_m:
            raise ValueError("rms_curvature_1_m must be <= max_abs_curvature_1_m.")


@dataclass(frozen=True)
class RunResult(CanonicalRecord):
    """Outcome of one analysis run against a named revision."""

    run_id: str
    revision_id: str
    status: str
    started_at_utc: str
    finished_at_utc: str
    hydrostatics: HydrostaticState | None = None
    fairness: FairnessDiagnostics | None = None
    stability: StabilityCurve | None = None
    sections: SectionSet | None = None
    message: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_id("run_id", self.run_id))
        object.__setattr__(self, "revision_id", require_id("revision_id", self.revision_id))
        object.__setattr__(self, "status", require_choice("status", self.status, RUN_STATUSES))
        object.__setattr__(self, "started_at_utc", require_utc("started_at_utc", self.started_at_utc))
        object.__setattr__(self, "finished_at_utc", require_utc("finished_at_utc", self.finished_at_utc))
        if self.hydrostatics is not None and not isinstance(self.hydrostatics, HydrostaticState):
            raise ValueError("hydrostatics must be a HydrostaticState or null.")
        if self.fairness is not None and not isinstance(self.fairness, FairnessDiagnostics):
            raise ValueError("fairness must be a FairnessDiagnostics or null.")
        if self.stability is not None and not isinstance(self.stability, StabilityCurve):
            raise ValueError("stability must be a StabilityCurve or null.")
        if self.sections is not None and not isinstance(self.sections, SectionSet):
            raise ValueError("sections must be a SectionSet or null.")
        if not isinstance(self.message, str) or "\x00" in self.message:
            raise ValueError("message must be a string without NUL bytes.")
        if self.status == "ok" and self.hydrostatics is None:
            raise ValueError("an ok RunResult must include hydrostatics.")
        if self.status != "ok" and not self.message.strip():
            raise ValueError("a rejected or failed RunResult must include a message.")
