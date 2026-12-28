"""Typed records for the Stage 0 precedents dataset and parametric study."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Mapping


VESSEL_CLASSES = (
    "racing_sail",
    "racer_cruiser",
    "cruising_sail",
    "powerboat",
)
POWERBOAT_HULL_TYPES = (
    "displacement",
    "semi_displacement",
    "planing",
)
PEER_STATUSES = (
    "below_min",
    "below_p25",
    "in_iqr",
    "above_p75",
    "above_max",
    "insufficient_data",
)


@dataclass(frozen=True)
class PrecedentVessel:
    """One built-vessel precedent.

    ``vessel_id`` is the schema ``id``. ``vessel_class`` is the schema
    ``category``. ``powerboat_hull_type`` is ``power.hull_regime`` when the
    vessel is a powerboat. ``record`` is the original JSON object and is
    never rewritten.
    """

    vessel_id: str
    name: str
    designer: str | None
    builder: str | None
    year_introduced: int | None
    vessel_class: str
    subcategory: str
    hull_material: str | None
    powerboat_hull_type: str | None
    dimensions: Mapping[str, Any]
    mass: Mapping[str, Any]
    coefficients: Mapping[str, Any] | None
    sail: Mapping[str, Any] | None
    power: Mapping[str, Any] | None
    provenance: Mapping[str, Any]
    extensions: Mapping[str, Any]
    record: Mapping[str, Any] = field(repr=False)

    def to_dict(self) -> dict[str, Any]:
        payload = dict(self.record)
        payload["vessel_id"] = self.vessel_id
        payload["vessel_class"] = self.vessel_class
        payload["powerboat_hull_type"] = self.powerboat_hull_type
        return payload

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> PrecedentVessel:
        power = record.get("power")
        hull_type = None
        if isinstance(power, Mapping):
            regime = power.get("hull_regime")
            hull_type = str(regime) if regime is not None else None
        coefficients = record.get("coefficients")
        sail = record.get("sail")
        return cls(
            vessel_id=str(record["id"]),
            name=str(record["name"]),
            designer=None if record.get("designer") is None else str(record["designer"]),
            builder=None if record.get("builder") is None else str(record["builder"]),
            year_introduced=None
            if record.get("year_introduced") is None
            else int(record["year_introduced"]),
            vessel_class=str(record["category"]),
            subcategory=str(record["subcategory"]),
            hull_material=None
            if record.get("hull_material") is None
            else str(record["hull_material"]),
            powerboat_hull_type=hull_type,
            dimensions=dict(record.get("dimensions") or {}),
            mass=dict(record.get("mass") or {}),
            coefficients=None if coefficients is None else dict(coefficients),
            sail=None if sail is None else dict(sail),
            power=None if power is None else dict(power),
            provenance=dict(record.get("provenance") or {}),
            extensions=dict(record.get("extensions") or {}),
            record=dict(record),
        )


@dataclass(frozen=True)
class ParametricStudyFilter:
    """Inclusive Stage 0 peer-set filter. Unset fields are ignored."""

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
        return {item.name: getattr(self, item.name) for item in fields(self)}


@dataclass(frozen=True)
class MetricSummary:
    """Finite-observation summary for one numeric metric."""

    count: int
    min: float | None
    p25: float | None
    median: float | None
    p75: float | None
    max: float | None
    mean: float | None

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
    """One candidate metric classified against the matched peer set."""

    metric: str
    value: float | None
    status: str
    summary: MetricSummary | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "value": self.value,
            "status": self.status,
            "summary": None if self.summary is None else self.summary.to_dict(),
        }


@dataclass(frozen=True)
class ParametricStudyResult:
    """Matched peers, per-metric summaries, and the filter that produced them."""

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
