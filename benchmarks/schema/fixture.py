"""Versioned canonical schema for Phase 0 hydrostatic benchmark fixtures."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[1]

UNITS = {
    "volume": "m^3",
    "displacement": "kg",
    "lcb": "m",
    "tcb": "m",
    "vcb": "m",
    "waterplane_area": "m^2",
    "lcf": "m",
    "tcf": "m",
    "i_t": "m^4",
    "i_l": "m^4",
    "bm_t": "m",
    "bm_l": "m",
    "kb": "m",
    "km_t": "m",
    "km_l": "m",
    "gm_t": "m",
    "gm_l": "m",
    "wetted_surface": "m^2",
    "gz": "m",
    "longitudinal_arm": "m",
    "equilibrium_draft": "m",
}
LENGTH_POWER = {
    "volume": 3, "displacement": 3, "waterplane_area": 2, "wetted_surface": 2,
    "i_t": 4, "i_l": 4,
}
UNIT_TO_M = {"m": 1.0, "mm": 0.001, "cm": 0.01, "ft": 0.3048}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SourceRights(Strict):
    origin: str
    license: str
    rights: str
    restricted_data: Literal[False] = False


class HullParameters(Strict):
    length: float = Field(gt=0)
    beam: float = Field(gt=0)
    depth: float = Field(gt=0)


class HullDefinition(Strict):
    shape: Literal["barge", "wedge", "vwedge", "ellipsoid"]
    parameters: HullParameters
    definition: str


class Artifact(Strict):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class GeometryArtifact(Strict):
    refinement: int = Field(ge=1)
    vertices: int = Field(ge=0)
    triangles: int = Field(ge=0)
    geometry_sha256: str
    files: dict[str, Artifact]
    max_vertex_deviation_m: float = Field(ge=0)
    tolerance_note: str


class Transform(Strict):
    """Stored coordinates = (linear @ canonical_SI + translation_m) / unit_to_m."""
    linear: list[list[float]] = Field(default_factory=lambda: [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]])
    translation_m: tuple[float, float, float] = (0., 0., 0.)
    input_unit: Literal["m", "mm", "cm", "ft"] = "m"
    mode: Literal["identity", "native", "normalize"] = "identity"

    @model_validator(mode="after")
    def check_orthogonal(self):
        a = np.asarray(self.linear, dtype=float)
        if a.shape != (3, 3) or not np.allclose(a.T @ a, np.eye(3), atol=1e-12):
            raise ValueError("linear transform must be a 3x3 orthogonal matrix")
        if not np.allclose(a[2], [0, 0, 1], atol=1e-12):
            raise ValueError("input coordinate transform must preserve the vertical axis")
        return self


class Waterplane(Strict):
    draft_m: float
    heel_deg: float = 0.0
    trim_deg: float = 0.0
    definition: str = "n.p <= n.(0,0,draft); R=Ry(trim)@Rx(heel); n=R^T ez"


class LoadingCondition(Strict):
    density_kg_m3: float = Field(default=1025.0, gt=0)
    cog_m: tuple[float, float, float] = (0.0, 0.0, 0.8)
    target_volume_m3: float | None = Field(default=None, gt=0)


class Tolerance(Strict):
    relative: float = Field(ge=0)
    absolute_scale: float = Field(ge=0)
    characteristic_length_m: float = Field(default=1.0, gt=0)
    status: Literal["provisional_pending_naval_architect_review"] = "provisional_pending_naval_architect_review"


class ExpectedRejection(Strict):
    code: str
    defect: str


class Fixture(Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    id: str = Field(pattern=r"^B0[1-5]_[a-z0-9_]+$")
    benchmark: Literal["B01", "B02", "B03", "B04", "B05"]
    description: str
    source: SourceRights
    coordinate_convention: str = (
        "+x forward, +y port, +z up; origin at horizontal center of bounding box, keel z=0; "
        "SI metres, kilograms; angles in degrees; positive heel lowers starboard; positive trim lowers bow"
    )
    hull: HullDefinition
    geometry: GeometryArtifact
    waterplane: Waterplane
    loading: LoadingCondition
    transform: Transform = Field(default_factory=Transform)
    calculation: Literal["fixed_waterplane", "constant_volume_gz"] = "fixed_waterplane"
    expected: dict[str, float] = Field(default_factory=dict)
    expected_units: dict[str, str] = Field(default_factory=dict)
    expected_rejection: ExpectedRejection | None = None
    tolerance: Tolerance
    reference_method: str
    base_fixture: str | None = None
    compare_metrics: list[str] | None = None

    @model_validator(mode="after")
    def check_consistency(self):
        if not self.id.startswith(self.benchmark + "_"):
            raise ValueError("fixture id must start with benchmark id")
        if self.benchmark == "B05":
            if self.expected_rejection is None:
                raise ValueError("B05 requires expected rejection")
            if self.expected:
                raise ValueError("rejection fixture cannot also define numeric expectations")
        else:
            if self.expected_rejection is not None or not self.expected:
                raise ValueError("numeric fixture requires expected values")
        unknown = set(self.expected)-set(UNITS)
        if unknown:
            raise ValueError(f"unknown metrics: {sorted(unknown)}")
        if self.expected_units != {k: UNITS[k] for k in self.expected}:
            raise ValueError("expected units do not match canonical units")
        if self.calculation == "constant_volume_gz" and self.loading.target_volume_m3 is None:
            raise ValueError("constant-volume calculation requires target volume")
        if self.compare_metrics is not None and not set(self.compare_metrics) <= set(self.expected):
            raise ValueError("compare_metrics must be a subset of expected metrics")
        return self


def canonical_hash(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def load_fixture(path) -> Fixture:
    return Fixture.model_validate_json(Path(path).read_text())


def load_all(root: Path = ROOT) -> list[Fixture]:
    return [load_fixture(p) for p in sorted((root/"fixtures").glob("B0*.json"))]


def metric_tolerance(tol: Tolerance, metric: str, expected: float) -> float:
    power = LENGTH_POWER.get(metric, 1)
    return max(tol.relative*abs(expected), tol.absolute_scale*tol.characteristic_length_m**power)
