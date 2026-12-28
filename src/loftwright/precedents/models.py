"""Typed records for the Stage 0 Parametric Study precedent dataset."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


VESSEL_CLASSES = frozenset(
    {"racing_sail", "racer_cruiser", "cruising_sail", "powerboat"}
)
POWERBOAT_HULL_TYPES = frozenset(
    {"displacement", "semi_displacement", "planing"}
)
SCHEMA_VERSION = "1.0"

PEER_CLASSIFICATIONS = frozenset(
    {
        "below_min",
        "below_p25",
        "in_iqr",
        "above_p75",
        "above_max",
        "insufficient_data",
    }
)


def _plain_mapping(value: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return dict(value)


@dataclass(frozen=True)
class PrecedentVessel:
    """One published built-vessel precedent.

    ``vessel_id`` is the dataset ``id``. Nested blocks keep the schema 1.0
    layout so ``to_dict()`` round-trips the original record.
    """

    vessel_id: str
    name: str
    designer: str | None
    builder: str | None
    year_introduced: int | None
    vessel_class: str
    subcategory: str
    hull_material: str | None
    dimensions: Mapping[str, Any]
    mass: Mapping[str, Any]
    coefficients: Mapping[str, Any] | None
    sail: Mapping[str, Any] | None
    power: Mapping[str, Any] | None
    provenance: Mapping[str, Any]
    extensions: Mapping[str, Any] = field(default_factory=dict)
    record: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @property
    def loa_m(self) -> float | None:
        return _optional_float(self.dimensions.get("loa_m"))

    @property
    def lwl_m(self) -> float | None:
        return _optional_float(self.dimensions.get("lwl_m"))

    @property
    def draft_m(self) -> float | None:
        return _optional_float(self.dimensions.get("draft_m"))

    @property
    def displacement_kg(self) -> float | None:
        return _optional_float(self.mass.get("displacement_kg"))

    @property
    def powerboat_hull_type(self) -> str | None:
        if not isinstance(self.power, Mapping):
            return None
        value = self.power.get("hull_regime")
        return str(value) if isinstance(value, str) else None

    def to_dict(self) -> dict[str, Any]:
        if self.record:
            return dict(self.record)
        payload: dict[str, Any] = {
            "id": self.vessel_id,
            "name": self.name,
            "designer": self.designer,
            "builder": self.builder,
            "year_introduced": self.year_introduced,
            "category": self.vessel_class,
            "subcategory": self.subcategory,
            "hull_material": self.hull_material,
            "dimensions": dict(self.dimensions),
            "mass": dict(self.mass),
            "coefficients": _plain_mapping(self.coefficients),
            "sail": _plain_mapping(self.sail),
            "power": _plain_mapping(self.power),
            "provenance": dict(self.provenance),
            "extensions": dict(self.extensions),
        }
        return payload


@dataclass(frozen=True)
class ParametricStudyFilter:
    """Inclusive Stage 0 peer-set filter. ``None`` means unconstrained."""

    vessel_class: str | None = None
    powerboat_hull_type: str | None = None
    loa_min_m: float | None = None
    loa_max_m: float | None = None
    lwl_min_m: float | None = None
    lwl_max_m: float | None = None
    displacement_min_kg: float | None = None
    displacement_max_kg: float | None = None
    draft_max_m: float | None = None
    year_min: int | None = None
    year_max: int | None = None
    designer: str | None = None
    builder: str | None = None
    query: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "vessel_class": self.vessel_class,
            "powerboat_hull_type": self.powerboat_hull_type,
            "loa_min_m": self.loa_min_m,
            "loa_max_m": self.loa_max_m,
            "lwl_min_m": self.lwl_min_m,
            "lwl_max_m": self.lwl_max_m,
            "displacement_min_kg": self.displacement_min_kg,
            "displacement_max_kg": self.displacement_max_kg,
            "draft_max_m": self.draft_max_m,
            "year_min": self.year_min,
            "year_max": self.year_max,
            "designer": self.designer,
            "builder": self.builder,
            "query": self.query,
        }


@dataclass(frozen=True)
class MetricSummary:
    """Quantile summary for one numeric metric over finite observations."""

    count: int
    min: float
    p25: float
    median: float
    p75: float
    max: float
    mean: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "min": self.min,
            "p25": self.p25,
            "median": self.median,
            "p75": self.p75,
            "max": self.max,
            "mean": self.mean,
        }


@dataclass(frozen=True)
class PeerComparison:
    """One candidate metric classified against the peer-set summary."""

    metric: str
    value: float | None
    classification: str
    summary: MetricSummary | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "value": self.value,
            "classification": self.classification,
            "summary": None if self.summary is None else self.summary.to_dict(),
        }


@dataclass(frozen=True)
class ParametricStudyResult:
    """Matched peers plus per-metric summaries for Stage 0."""

    study_filter: ParametricStudyFilter
    vessels: tuple[PrecedentVessel, ...]
    summary: Mapping[str, MetricSummary]
    count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "filter": self.study_filter.to_dict(),
            "count": self.count,
            "summary": {name: item.to_dict() for name, item in self.summary.items()},
            "vessels": [vessel.to_dict() for vessel in self.vessels],
        }


def _optional_float(value: object) -> float | None:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)
