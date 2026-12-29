"""Current-hull sampling, family envelopes, and descriptor tables."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.hull.parametric import design_bwl_m, half_section_yz, hull_layout
from loftwright.precedent_sections.descriptors import describe_hull_stations
from loftwright.precedent_sections.loader import PrecedentSectionHull, load_precedent_sections

DESCRIPTOR_KEYS = (
    "deadrise_deg",
    "max_curvature_per_m",
    "curvature_spike_ratio",
    "bilge_slackness",
    "flare_dwl_deg",
    "flare_sheer_deg",
    "curvature_sign_changes",
    "section_area_coeff",
    "local_beam_over_depth",
    "turn_z_over_depth",
    "min_bilge_radius_m",
    "turn_girth_m",
    "turn_girth_frac",
)


def current_hull_stations(params: HullParameters | None = None) -> dict[str, Any]:
    """Sample the reference loft at LWL stations 0..10, AP to FP."""
    params = params or HullParameters.reference_39ft()
    layout = hull_layout(params)
    stations = []
    for i in range(11):
        x = layout.x_ap + (i / 10.0) * params.lwl_m
        section = half_section_yz(params, float(x))
        stations.append(
            {
                "station": i,
                "x_over_lwl": i / 10.0,
                "half_breadth_m": [float(v) for v in section[:, 0]],
                "z_m": [float(v) for v in section[:, 1]],
            }
        )
    bwl = float(design_bwl_m(params))
    tc = float(params.canoe_body_draft_m or 0.557)
    return {
        "hull_id": "loftwright-39ft-current",
        "name": "Current Loftwright 39 ft reference hull",
        "family": "current_generator",
        "lwl_m": float(params.lwl_m),
        "bwl_m": bwl,
        "tc_m": tc,
        "bwl_over_tc": bwl / tc,
        "cm": float(params.midship_coeff_target),
        "stations": stations,
    }


def scale_factor_to_lwl(lwl_m: float, target_lwl_m: float) -> float:
    """Uniform scale that brings a hull to ``target_lwl_m``. Both axes use this factor."""
    if lwl_m <= 0.0 or target_lwl_m <= 0.0:
        raise ValueError("LWL values must be positive")
    return float(target_lwl_m) / float(lwl_m)


def scaled_station_yz(station: dict, scale: float) -> tuple[np.ndarray, np.ndarray]:
    """Return half-breadth and z after one uniform length scale."""
    y = np.asarray(station["half_breadth_m"], dtype=float) * float(scale)
    z = np.asarray(station["z_m"], dtype=float) * float(scale)
    return y, z


def family_groups(hulls: list[PrecedentSectionHull] | None = None) -> dict[str, list[PrecedentSectionHull]]:
    groups: dict[str, list[PrecedentSectionHull]] = defaultdict(list)
    for hull in hulls or load_precedent_sections():
        groups[hull.family].append(hull)
    return dict(groups)


def hull_descriptor_table(
    stations: list[dict],
    *,
    bwl_m: float | None = None,
    tc_m: float | None = None,
    cm: float | None = None,
) -> list[dict]:
    return describe_hull_stations(stations, bwl_m=bwl_m, tc_m=tc_m, cm=cm)


def family_envelope(hulls: list[PrecedentSectionHull]) -> dict[str, Any]:
    """Per-station min/max envelope for one family. Spread is kept, not averaged away."""
    by_station: dict[int, list[dict]] = defaultdict(list)
    per_hull = []
    for hull in hulls:
        rows = describe_hull_stations(hull.stations, bwl_m=hull.bwl_m, tc_m=hull.tc_m, cm=hull.cm)
        per_hull.append(
            {
                "hull_id": hull.hull_id,
                "bwl_over_tc": hull.bwl_m / hull.tc_m,
                "stations": rows,
            }
        )
        for row in rows:
            by_station[int(row["station"])].append(row)
    envelope = {}
    for station, rows in sorted(by_station.items()):
        stats = {}
        for key in DESCRIPTOR_KEYS:
            values = [float(row[key]) for row in rows if np.isfinite(float(row[key]))]
            stats[key] = {
                "min": min(values) if values else None,
                "max": max(values) if values else None,
                "values": values,
            }
        envelope[str(station)] = stats
    return {"hulls": per_hull, "envelope": envelope}


def station_outside_envelope(row: dict, envelope_station: dict, keys: tuple[str, ...] = DESCRIPTOR_KEYS) -> list[str]:
    misses = []
    for key in keys:
        band = envelope_station.get(key) or {}
        lo, hi = band.get("min"), band.get("max")
        if lo is None or hi is None:
            continue
        value = float(row[key])
        if value < lo - 1e-9 or value > hi + 1e-9:
            misses.append(key)
    return misses
