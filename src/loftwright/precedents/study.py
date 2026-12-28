"""Stage 0 Parametric Study: peer filtering, summaries, and candidate comparison."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence
import math

from loftwright.precedents.loader import (
    KG_PER_LONG_TON,
    M_PER_FT,
    SEAWATER_KG_M3,
    PrecedentsError,
)
from loftwright.precedents.models import (
    POWERBOAT_HULL_TYPES,
    VESSEL_CLASSES,
    MetricSummary,
    ParametricStudyFilter,
    ParametricStudyResult,
    PeerComparison,
    PrecedentVessel,
)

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
    "lwl_beam_ratio",
    "slr_cruise",
    "slr_max",
)
STUDY_METRICS = (
    DIMENSION_METRICS
    + MASS_METRICS
    + SAIL_METRICS
    + POWER_METRICS
    + COEFFICIENT_METRICS
    + DERIVED_METRICS
)


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def linear_percentile(sorted_values: Sequence[float], percent: float) -> float:
    """Inclusive linear percentile matching ``numpy.percentile(..., method='linear')``.

    For a sorted sample of length ``n``, the rank is ``(n - 1) * percent / 100``.
    """
    if not sorted_values:
        raise ValueError("percentile requires at least one observation.")
    if percent <= 0.0:
        return float(sorted_values[0])
    if percent >= 100.0:
        return float(sorted_values[-1])
    rank = (len(sorted_values) - 1) * (percent / 100.0)
    low = int(math.floor(rank))
    high = int(math.ceil(rank))
    if low == high:
        return float(sorted_values[low])
    weight = rank - low
    return float(sorted_values[low] + (sorted_values[high] - sorted_values[low]) * weight)


def summarize_metric(values: Iterable[float]) -> MetricSummary:
    """Summarize finite observations. An empty sample yields null statistics."""
    finite = [float(value) for value in values if math.isfinite(float(value))]
    if not finite:
        return MetricSummary(
            count=0, min=None, p25=None, median=None, p75=None, max=None, mean=None
        )
    ordered = sorted(finite)
    count = len(ordered)
    return MetricSummary(
        count=count,
        min=ordered[0],
        p25=linear_percentile(ordered, 25.0),
        median=linear_percentile(ordered, 50.0),
        p75=linear_percentile(ordered, 75.0),
        max=ordered[-1],
        mean=sum(ordered) / count,
    )


def vessel_metrics(vessel: PrecedentVessel) -> dict[str, float]:
    """Return finite numeric metrics for one vessel. Missing fields are omitted."""
    metrics: dict[str, float] = {}
    for key in DIMENSION_METRICS:
        number = _finite(vessel.dimensions.get(key))
        if number is not None:
            metrics[key] = number
    for key in MASS_METRICS:
        number = _finite(vessel.mass.get(key))
        if number is not None:
            metrics[key] = number
    if vessel.sail is not None:
        for key in SAIL_METRICS:
            number = _finite(vessel.sail.get(key))
            if number is not None:
                metrics[key] = number
    if vessel.power is not None:
        for key in POWER_METRICS:
            number = _finite(vessel.power.get(key))
            if number is not None:
                metrics[key] = number
    if vessel.coefficients is not None:
        for key in COEFFICIENT_METRICS:
            number = _finite(vessel.coefficients.get(key))
            if number is not None:
                metrics[key] = number

    lwl = metrics.get("lwl_m")
    beam = metrics.get("beam_m")
    disp = metrics.get("displacement_kg")
    sail_area = metrics.get("sail_area_m2")
    if disp is not None and lwl is not None and lwl > 0.0:
        lwl_ft = lwl / M_PER_FT
        dl = (disp / KG_PER_LONG_TON) / ((0.01 * lwl_ft) ** 3)
        if math.isfinite(dl) and dl > 0.0:
            metrics["dl_ratio"] = dl
    if sail_area is not None and disp is not None and disp > 0.0:
        volume = disp / SEAWATER_KG_M3
        sad = sail_area / (volume ** (2.0 / 3.0))
        if math.isfinite(sad) and sad > 0.0:
            metrics["sa_d_ratio"] = sad
    if lwl is not None and beam is not None and beam > 0.0:
        ratio = lwl / beam
        if math.isfinite(ratio) and ratio > 0.0:
            metrics["lwl_beam_ratio"] = ratio
    if vessel.power is not None and lwl is not None and lwl > 0.0:
        lwl_ft = lwl / M_PER_FT
        cruise = metrics.get("cruise_speed_kts")
        top = metrics.get("max_speed_kts")
        if cruise is not None:
            slr = cruise / math.sqrt(lwl_ft)
            if math.isfinite(slr) and slr > 0.0:
                metrics["slr_cruise"] = slr
        if top is not None:
            slr = top / math.sqrt(lwl_ft)
            if math.isfinite(slr) and slr > 0.0:
                metrics["slr_max"] = slr
    return metrics


def _contains(haystack: str | None, needle: str) -> bool:
    if haystack is None:
        return False
    return needle.casefold() in haystack.casefold()


def _matches_query(vessel: PrecedentVessel, query: str) -> bool:
    notes = vessel.provenance.get("notes")
    fields = (
        vessel.vessel_id,
        vessel.name,
        vessel.designer,
        vessel.builder,
        vessel.vessel_class,
        vessel.subcategory,
        vessel.hull_material,
        vessel.powerboat_hull_type,
        notes if isinstance(notes, str) else None,
    )
    return any(_contains(field, query) for field in fields)


def _passes_numeric_window(
    value: float | None,
    *,
    minimum: float | None,
    maximum: float | None,
) -> bool:
    if minimum is None and maximum is None:
        return True
    if value is None:
        return False
    if minimum is not None and value < minimum:
        return False
    if maximum is not None and value > maximum:
        return False
    return True


def vessel_matches(vessel: PrecedentVessel, study_filter: ParametricStudyFilter) -> bool:
    """Return True when ``vessel`` satisfies every set filter field."""
    if study_filter.vessel_class is not None and vessel.vessel_class != study_filter.vessel_class:
        return False
    if study_filter.powerboat_hull_type is not None:
        if vessel.powerboat_hull_type != study_filter.powerboat_hull_type:
            return False
    loa = _finite(vessel.dimensions.get("loa_m"))
    lwl = _finite(vessel.dimensions.get("lwl_m"))
    disp = _finite(vessel.mass.get("displacement_kg"))
    draft = _finite(vessel.dimensions.get("draft_m"))
    if not _passes_numeric_window(loa, minimum=study_filter.loa_min_m, maximum=study_filter.loa_max_m):
        return False
    if not _passes_numeric_window(lwl, minimum=study_filter.lwl_min_m, maximum=study_filter.lwl_max_m):
        return False
    if not _passes_numeric_window(
        disp,
        minimum=study_filter.displacement_min_kg,
        maximum=study_filter.displacement_max_kg,
    ):
        return False
    if study_filter.draft_max_m is not None:
        if draft is None or draft > study_filter.draft_max_m:
            return False
    if study_filter.year_min is not None or study_filter.year_max is not None:
        year = vessel.year_introduced
        if year is None:
            return False
        if study_filter.year_min is not None and year < study_filter.year_min:
            return False
        if study_filter.year_max is not None and year > study_filter.year_max:
            return False
    if study_filter.designer is not None and not _contains(vessel.designer, study_filter.designer):
        return False
    if study_filter.builder is not None and not _contains(vessel.builder, study_filter.builder):
        return False
    if study_filter.query is not None and study_filter.query.strip():
        if not _matches_query(vessel, study_filter.query.strip()):
            return False
    return True


def _validate_filter(study_filter: ParametricStudyFilter) -> None:
    if study_filter.vessel_class is not None and study_filter.vessel_class not in VESSEL_CLASSES:
        raise PrecedentsError(
            f"unknown vessel class {study_filter.vessel_class!r}; "
            f"expected one of {', '.join(VESSEL_CLASSES)}."
        )
    if (
        study_filter.powerboat_hull_type is not None
        and study_filter.powerboat_hull_type not in POWERBOAT_HULL_TYPES
    ):
        raise PrecedentsError(
            f"unknown powerboat hull type {study_filter.powerboat_hull_type!r}; "
            f"expected one of {', '.join(POWERBOAT_HULL_TYPES)}."
        )
    for name in (
        "loa_min_m",
        "loa_max_m",
        "lwl_min_m",
        "lwl_max_m",
        "displacement_min_kg",
        "displacement_max_kg",
        "draft_max_m",
    ):
        value = getattr(study_filter, name)
        if value is None:
            continue
        number = _finite(value)
        if number is None:
            raise PrecedentsError(f"{name} must be a finite number.")
    if (
        study_filter.loa_min_m is not None
        and study_filter.loa_max_m is not None
        and study_filter.loa_min_m > study_filter.loa_max_m
    ):
        raise PrecedentsError("loa_min_m must be <= loa_max_m.")
    if (
        study_filter.lwl_min_m is not None
        and study_filter.lwl_max_m is not None
        and study_filter.lwl_min_m > study_filter.lwl_max_m
    ):
        raise PrecedentsError("lwl_min_m must be <= lwl_max_m.")
    if (
        study_filter.displacement_min_kg is not None
        and study_filter.displacement_max_kg is not None
        and study_filter.displacement_min_kg > study_filter.displacement_max_kg
    ):
        raise PrecedentsError("displacement_min_kg must be <= displacement_max_kg.")


def run_parametric_study(
    vessels: Sequence[PrecedentVessel],
    study_filter: ParametricStudyFilter | None = None,
) -> ParametricStudyResult:
    """Filter ``vessels`` and summarize every numeric metric in the peer set."""
    filt = study_filter or ParametricStudyFilter()
    _validate_filter(filt)
    matched = tuple(vessel for vessel in vessels if vessel_matches(vessel, filt))
    observations: dict[str, list[float]] = {name: [] for name in STUDY_METRICS}
    extra: dict[str, list[float]] = {}
    for vessel in matched:
        metrics = vessel_metrics(vessel)
        for name, value in metrics.items():
            if name in observations:
                observations[name].append(value)
            else:
                extra.setdefault(name, []).append(value)
    summary: dict[str, MetricSummary] = {}
    for name in STUDY_METRICS:
        values = observations[name]
        if values:
            summary[name] = summarize_metric(values)
    for name, values in extra.items():
        if values:
            summary[name] = summarize_metric(values)
    return ParametricStudyResult(
        study_filter=filt,
        vessels=matched,
        summary=summary,
        count=len(matched),
    )


def classify_against_summary(value: float, summary: MetricSummary) -> str:
    """Classify one finite candidate value against a peer summary."""
    if summary.count < 3 or summary.min is None or summary.max is None:
        return "insufficient_data"
    if summary.p25 is None or summary.p75 is None:
        return "insufficient_data"
    if value < summary.min:
        return "below_min"
    if value > summary.max:
        return "above_max"
    if value < summary.p25:
        return "below_p25"
    if value > summary.p75:
        return "above_p75"
    return "in_iqr"


def compare_candidate(
    study: ParametricStudyResult,
    candidate_metrics: Mapping[str, Any],
) -> dict[str, PeerComparison]:
    """Classify each candidate metric against the matched peer set."""
    comparisons: dict[str, PeerComparison] = {}
    names = list(study.summary)
    for name in candidate_metrics:
        if name not in names:
            names.append(str(name))
    for name in names:
        summary = study.summary.get(name)
        raw = candidate_metrics.get(name)
        value = _finite(raw) if raw is not None else None
        if summary is None or value is None:
            status = "insufficient_data"
        else:
            status = classify_against_summary(value, summary)
        comparisons[name] = PeerComparison(
            metric=name,
            value=value,
            status=status,
            summary=summary,
        )
    return comparisons
