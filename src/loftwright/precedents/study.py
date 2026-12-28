"""Stage 0 Parametric Study: filter built-vessel peers and summarize metrics.

Quantiles use the inclusive linear method: for a sorted sample of ``n``
observations the position of quantile ``q`` is ``(n - 1) * q``. Missing
metrics are omitted; they are never zero-filled.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence
import math

from loftwright.precedents.models import (
    POWERBOAT_HULL_TYPES,
    VESSEL_CLASSES,
    MetricSummary,
    ParametricStudyFilter,
    ParametricStudyResult,
    PeerComparison,
    PrecedentVessel,
)

M_PER_FT = 0.3048
KG_PER_LONG_TON = 1016.0469088
SEAWATER_KG_M3 = 1025.0

DIMENSION_METRICS = (
    "loa_m",
    "lwl_m",
    "beam_m",
    "bwl_m",
    "draft_m",
    "canoe_body_draft_m",
    "freeboard_mid_m",
    "hull_length_m",
)
MASS_METRICS = ("displacement_kg", "ballast_kg")
SAIL_METRICS = ("sail_area_m2", "i_m", "j_m", "p_m", "e_m")
POWER_METRICS = (
    "deadrise_transom_deg",
    "deadrise_mid_deg",
    "power_kw",
    "cruise_speed_kts",
    "max_speed_kts",
    "fuel_l",
    "range_nm",
)
COEFFICIENT_METRICS = ("cb", "cp", "cm", "cwp", "lcb_pct_lwl")
DERIVED_METRICS = (
    "dl_ratio",
    "sa_d_ratio",
    "lwl_over_beam",
    "lwl_over_bwl",
    "ballast_ratio",
    "slr_cruise",
    "slr_max",
)


def run_parametric_study(
    vessels: Sequence[PrecedentVessel],
    study_filter: ParametricStudyFilter | None = None,
) -> ParametricStudyResult:
    """Filter ``vessels`` and summarize every finite numeric metric in the peer set."""
    filt = study_filter or ParametricStudyFilter()
    _validate_filter(filt)
    matched = tuple(vessel for vessel in vessels if _matches(vessel, filt))
    summary = _summaries(matched)
    return ParametricStudyResult(
        study_filter=filt,
        vessels=matched,
        summary=summary,
        count=len(matched),
    )


def compare_candidate(
    study: ParametricStudyResult,
    candidate_metrics: Mapping[str, Any],
) -> tuple[PeerComparison, ...]:
    """Classify each candidate metric against the peer-set quantiles."""
    comparisons: list[PeerComparison] = []
    for metric, raw in candidate_metrics.items():
        value = _finite_number(raw)
        summary = study.summary.get(metric)
        if summary is None or summary.count < 3 or value is None:
            comparisons.append(
                PeerComparison(
                    metric=str(metric),
                    value=value,
                    classification="insufficient_data",
                    summary=summary,
                )
            )
            continue
        comparisons.append(
            PeerComparison(
                metric=str(metric),
                value=value,
                classification=_classify(value, summary),
                summary=summary,
            )
        )
    return tuple(comparisons)


def vessel_metrics(vessel: PrecedentVessel) -> dict[str, float]:
    """Return finite reported and derived metrics for one vessel."""
    metrics: dict[str, float] = {}
    for key in DIMENSION_METRICS:
        _maybe_put(metrics, key, vessel.dimensions.get(key))
    for key in MASS_METRICS:
        _maybe_put(metrics, key, vessel.mass.get(key))
    if isinstance(vessel.sail, Mapping):
        for key in SAIL_METRICS:
            _maybe_put(metrics, key, vessel.sail.get(key))
    if isinstance(vessel.power, Mapping):
        for key in POWER_METRICS:
            _maybe_put(metrics, key, vessel.power.get(key))
    if isinstance(vessel.coefficients, Mapping):
        for key in COEFFICIENT_METRICS:
            _maybe_put(metrics, key, vessel.coefficients.get(key))
    metrics.update(_derived_metrics(vessel, metrics))
    return metrics


def _derived_metrics(vessel: PrecedentVessel, reported: Mapping[str, float]) -> dict[str, float]:
    derived: dict[str, float] = {}
    lwl = reported.get("lwl_m")
    beam = reported.get("beam_m")
    bwl = reported.get("bwl_m")
    disp = reported.get("displacement_kg")
    ballast = reported.get("ballast_kg")
    sail_area = reported.get("sail_area_m2")
    if disp is not None and lwl is not None and lwl > 0.0:
        lwl_ft = lwl / M_PER_FT
        dl = (disp / KG_PER_LONG_TON) / ((0.01 * lwl_ft) ** 3)
        if math.isfinite(dl) and dl > 0.0:
            derived["dl_ratio"] = dl
    if sail_area is not None and disp is not None and disp > 0.0:
        vol = disp / SEAWATER_KG_M3
        sad = sail_area / (vol ** (2.0 / 3.0))
        if math.isfinite(sad) and sad > 0.0:
            derived["sa_d_ratio"] = sad
    if lwl is not None and beam is not None and beam > 0.0:
        ratio = lwl / beam
        if math.isfinite(ratio) and ratio > 0.0:
            derived["lwl_over_beam"] = ratio
    if lwl is not None and bwl is not None and bwl > 0.0:
        ratio = lwl / bwl
        if math.isfinite(ratio) and ratio > 0.0:
            derived["lwl_over_bwl"] = ratio
    if ballast is not None and disp is not None and disp > 0.0:
        ratio = ballast / disp
        if math.isfinite(ratio) and ratio >= 0.0:
            derived["ballast_ratio"] = ratio
    if lwl is not None and lwl > 0.0:
        lwl_ft = lwl / M_PER_FT
        cruise = reported.get("cruise_speed_kts")
        top = reported.get("max_speed_kts")
        if cruise is not None:
            slr = cruise / math.sqrt(lwl_ft)
            if math.isfinite(slr) and slr > 0.0:
                derived["slr_cruise"] = slr
        if top is not None:
            slr = top / math.sqrt(lwl_ft)
            if math.isfinite(slr) and slr > 0.0:
                derived["slr_max"] = slr
    return derived


def _summaries(vessels: Sequence[PrecedentVessel]) -> dict[str, MetricSummary]:
    buckets: dict[str, list[float]] = {}
    for vessel in vessels:
        for name, value in vessel_metrics(vessel).items():
            buckets.setdefault(name, []).append(value)
    summary: dict[str, MetricSummary] = {}
    for name in sorted(buckets):
        values = buckets[name]
        if not values:
            continue
        summary[name] = summarize_values(values)
    return summary


def summarize_values(values: Sequence[float]) -> MetricSummary:
    """Return count / min / p25 / median / p75 / max / mean for finite values."""
    finite = sorted(float(value) for value in values if _finite_number(value) is not None)
    if not finite:
        raise ValueError("summarize_values requires at least one finite observation.")
    return MetricSummary(
        count=len(finite),
        min=finite[0],
        p25=_quantile(finite, 0.25),
        median=_quantile(finite, 0.50),
        p75=_quantile(finite, 0.75),
        max=finite[-1],
        mean=sum(finite) / len(finite),
    )


def _quantile(sorted_values: Sequence[float], q: float) -> float:
    n = len(sorted_values)
    if n == 1:
        return float(sorted_values[0])
    position = (n - 1) * q
    low = int(math.floor(position))
    high = int(math.ceil(position))
    if low == high:
        return float(sorted_values[low])
    fraction = position - low
    return float(sorted_values[low] * (1.0 - fraction) + sorted_values[high] * fraction)


def _classify(value: float, summary: MetricSummary) -> str:
    if value < summary.min:
        return "below_min"
    if value < summary.p25:
        return "below_p25"
    if value <= summary.p75:
        return "in_iqr"
    if value <= summary.max:
        return "above_p75"
    return "above_max"


def _matches(vessel: PrecedentVessel, filt: ParametricStudyFilter) -> bool:
    if filt.vessel_class is not None and vessel.vessel_class != filt.vessel_class:
        return False
    if filt.powerboat_hull_type is not None:
        if vessel.powerboat_hull_type != filt.powerboat_hull_type:
            return False
    if not _in_range(vessel.loa_m, filt.loa_min_m, filt.loa_max_m):
        return False
    if not _in_range(vessel.lwl_m, filt.lwl_min_m, filt.lwl_max_m):
        return False
    if not _in_range(vessel.displacement_kg, filt.displacement_min_kg, filt.displacement_max_kg):
        return False
    if filt.draft_max_m is not None:
        if vessel.draft_m is None or vessel.draft_m > filt.draft_max_m:
            return False
    if filt.year_min is not None or filt.year_max is not None:
        if vessel.year_introduced is None:
            return False
        if filt.year_min is not None and vessel.year_introduced < filt.year_min:
            return False
        if filt.year_max is not None and vessel.year_introduced > filt.year_max:
            return False
    if filt.designer is not None and not _contains(vessel.designer, filt.designer):
        return False
    if filt.builder is not None and not _contains(vessel.builder, filt.builder):
        return False
    if filt.query is not None and not _query_hits(vessel, filt.query):
        return False
    return True


def _in_range(value: float | None, low: float | None, high: float | None) -> bool:
    if low is None and high is None:
        return True
    if value is None:
        return False
    if low is not None and value < low:
        return False
    if high is not None and value > high:
        return False
    return True


def _contains(haystack: str | None, needle: str) -> bool:
    if haystack is None:
        return False
    return needle.casefold() in haystack.casefold()


def _query_hits(vessel: PrecedentVessel, query: str) -> bool:
    needle = query.casefold()
    fields: Iterable[str | None] = (
        vessel.vessel_id,
        vessel.name,
        vessel.designer,
        vessel.builder,
        vessel.subcategory,
        vessel.vessel_class,
        vessel.hull_material,
        vessel.powerboat_hull_type,
    )
    return any(field is not None and needle in field.casefold() for field in fields)


def _validate_filter(filt: ParametricStudyFilter) -> None:
    if filt.vessel_class is not None and filt.vessel_class not in VESSEL_CLASSES:
        raise ValueError(f"unknown vessel class {filt.vessel_class!r}.")
    if filt.powerboat_hull_type is not None and filt.powerboat_hull_type not in POWERBOAT_HULL_TYPES:
        raise ValueError(f"unknown powerboat hull type {filt.powerboat_hull_type!r}.")
    _check_bounds("loa", filt.loa_min_m, filt.loa_max_m)
    _check_bounds("lwl", filt.lwl_min_m, filt.lwl_max_m)
    _check_bounds("displacement", filt.displacement_min_kg, filt.displacement_max_kg)
    if filt.draft_max_m is not None:
        _require_finite_bound("draft_max_m", filt.draft_max_m)
    if filt.year_min is not None and filt.year_max is not None and filt.year_min > filt.year_max:
        raise ValueError("year_min must be <= year_max.")


def _check_bounds(name: str, low: float | None, high: float | None) -> None:
    if low is not None:
        _require_finite_bound(f"{name}_min", low)
    if high is not None:
        _require_finite_bound(f"{name}_max", high)
    if low is not None and high is not None and low > high:
        raise ValueError(f"{name}_min must be <= {name}_max.")


def _require_finite_bound(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{name} must be a finite number.")


def _finite_number(value: object) -> float | None:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _maybe_put(metrics: dict[str, float], key: str, value: object) -> None:
    number = _finite_number(value)
    if number is not None:
        metrics[key] = number
