"""Sectional-area curves measured from the precedent families.

Each hull is scaled uniformly to the design LWL. Station areas are integrated
from those offsets and divided by the hull peak, giving A/Amax against
x/LWL. A family shape is the weighted mean of those curves. The default
weights are equal. The shape is then scaled so its integral equals the SOR
displacement. Cp and LCB stay those of the shape, because scaling cannot
change them.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from loftwright.precedent_sections.loader import load_precedent_sections

DEFAULT_SECTION_FAMILY = "modern_performance_cruiser"


def _trapz(y: np.ndarray, x: np.ndarray) -> float:
    integrate = getattr(np, "trapezoid", None)
    if integrate is None:
        integrate = np.trapz
    return float(integrate(y, x))


def _close_to_dwl(y: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return the immersed polyline, closed on z = 0 when the last sample stops short."""
    order = np.argsort(z, kind="mergesort")
    y = np.asarray(y, dtype=np.float64)[order]
    z = np.asarray(z, dtype=np.float64)[order]
    if z[0] > 1e-12:
        return np.zeros(0), np.zeros(0)
    ys: list[float] = []
    zs: list[float] = []
    for i in range(len(z)):
        if z[i] <= 1e-12:
            ys.append(float(y[i]))
            zs.append(float(min(z[i], 0.0)))
            if z[i] >= -1e-12:
                break
            continue
        if i == 0 or z[i - 1] > -1e-12:
            break
        t = (0.0 - float(z[i - 1])) / float(z[i] - z[i - 1])
        ys.append(float(y[i - 1] + t * (y[i] - y[i - 1])))
        zs.append(0.0)
        break
    else:
        if zs and zs[-1] < -1e-12:
            ys.append(ys[-1])
            zs.append(0.0)
    return np.asarray(ys, dtype=np.float64), np.asarray(zs, dtype=np.float64)


def immersed_area_m2(half_breadth_m: np.ndarray, z_m: np.ndarray) -> float:
    """Immersed sectional area of a half-station, doubled and closed at the DWL."""
    y, z = _close_to_dwl(half_breadth_m, z_m)
    if len(z) < 2:
        return 0.0
    return float(2.0 * _trapz(y, z))


def _dwl_half_beam(y: np.ndarray, z: np.ndarray) -> float:
    hits = np.flatnonzero(z >= -1e-12)
    if len(hits) == 0:
        return float(y[-1])
    return float(y[int(hits[0])])


@lru_cache(maxsize=32)
def scaled_hull_areas(hull_id: str, lwl_m: float) -> tuple[float, ...]:
    """Station areas of one precedent after a uniform scale to ``lwl_m``."""
    hull = next(item for item in load_precedent_sections() if item.hull_id == hull_id)
    scale = float(lwl_m) / float(hull.lwl_m)
    areas = []
    for station in hull.stations:
        y = np.asarray(station["half_breadth_m"], dtype=np.float64) * scale
        z = np.asarray(station["z_m"], dtype=np.float64) * scale
        areas.append(immersed_area_m2(y, z))
    return tuple(areas)


@lru_cache(maxsize=16)
def family_hull_ids(family: str) -> tuple[str, ...]:
    ids = tuple(hull.hull_id for hull in load_precedent_sections() if hull.family == family)
    if not ids:
        raise ValueError(f"unknown section family {family!r}")
    return ids


def family_shape(
    family: str,
    lwl_m: float,
    weights: tuple[float, ...] | None = None,
) -> np.ndarray:
    """Weighted mean of nondimensional A/Amax, renormalized to a unit peak."""
    ids = family_hull_ids(family)
    if weights is None:
        weights = tuple(1.0 for _ in ids)
    if len(weights) != len(ids):
        raise ValueError("family SAC weights must match the family hull count")
    total = float(sum(weights))
    if total <= 0.0:
        raise ValueError("family SAC weights must sum to a positive value")
    shape = np.zeros(11, dtype=np.float64)
    for hull_id, weight in zip(ids, weights):
        areas = np.asarray(scaled_hull_areas(hull_id, lwl_m), dtype=np.float64)
        shape += float(weight) * areas / max(float(np.max(areas)), 1e-9)
    shape /= total
    shape[0] = 0.0
    shape[-1] = 0.0
    return shape / max(float(np.max(shape)), 1e-9)


def blend_shape(
    family: str,
    lwl_m: float,
    *,
    blend_family: str | None = None,
    blend: float = 0.0,
    weights: tuple[float, ...] | None = None,
) -> np.ndarray:
    """Family SAC shape, optionally blended toward another family."""
    base = family_shape(family, lwl_m, weights)
    if not blend_family or blend <= 0.0:
        return base
    other = family_shape(blend_family, lwl_m)
    w = min(1.0, max(0.0, float(blend)))
    shape = (1.0 - w) * base + w * other
    shape[0] = 0.0
    shape[-1] = 0.0
    return shape / max(float(np.max(shape)), 1e-9)


def scale_shape_to_volume(shape: np.ndarray, lwl_m: float, volume_m3: float) -> np.ndarray:
    """Scale a unit-peak SAC shape so its integral equals ``volume_m3``."""
    xi = np.arange(len(shape), dtype=np.float64) / float(len(shape) - 1)
    unit_volume = _trapz(shape, xi * float(lwl_m))
    return np.asarray(shape, dtype=np.float64) * (float(volume_m3) / max(unit_volume, 1e-9))


def family_station_areas(
    family: str,
    lwl_m: float,
    bwl_m: float,
    tc_m: float,
    weights: tuple[float, ...] | None = None,
) -> np.ndarray:
    """Family SAC scaled to the design waterline beam and canoe draft."""
    shape = family_shape(family, lwl_m, weights)
    # Amplitude follows the design master-section scale. Cp and LCB stay
    # those of the nondimensional family shape.
    amax = 0.0
    ids = family_hull_ids(family)
    peaks = []
    for hull_id in ids:
        hull = next(item for item in load_precedent_sections() if item.hull_id == hull_id)
        scale = float(lwl_m) / float(hull.lwl_m)
        beams = []
        drafts = []
        for station in hull.stations:
            y = np.asarray(station["half_breadth_m"], dtype=np.float64) * scale
            z = np.asarray(station["z_m"], dtype=np.float64) * scale
            beams.append(_dwl_half_beam(y, z))
            drafts.append(float(-np.min(z)))
        y_scale = (0.5 * float(bwl_m)) / max(max(beams), 1e-9)
        z_scale = float(tc_m) / max(max(drafts), 1e-9)
        peaks.append(max(scaled_hull_areas(hull_id, lwl_m)) * y_scale * z_scale)
    amax = float(np.mean(peaks))
    return shape * amax


def blend_station_areas(
    family: str,
    lwl_m: float,
    bwl_m: float,
    tc_m: float,
    *,
    blend_family: str | None = None,
    blend: float = 0.0,
    weights: tuple[float, ...] | None = None,
    volume_m3: float | None = None,
) -> np.ndarray:
    """Family station areas, optionally blended and scaled to a volume."""
    shape = blend_shape(family, lwl_m, blend_family=blend_family, blend=blend, weights=weights)
    if volume_m3 is not None:
        return scale_shape_to_volume(shape, lwl_m, volume_m3)
    base = family_station_areas(family, lwl_m, bwl_m, tc_m, weights)
    if not blend_family or blend <= 0.0:
        return base
    other = family_station_areas(blend_family, lwl_m, bwl_m, tc_m)
    w = min(1.0, max(0.0, float(blend)))
    areas = (1.0 - w) * base + w * other
    return areas


def sac_coefficients(areas: np.ndarray, lwl_m: float) -> tuple[float, float, float, float]:
    """Return volume, Amax, Cp, and LCB percent of LWL from the FP."""
    xi = np.arange(len(areas), dtype=np.float64) / float(len(areas) - 1)
    xs = xi * float(lwl_m)
    volume = _trapz(areas, xs)
    amax = float(np.max(areas))
    cp = volume / max(amax * float(lwl_m), 1e-9)
    moment = _trapz(areas * xs, xs)
    lcb_from_ap = 0.5 * float(lwl_m) if volume <= 0.0 else moment / volume
    lcb_pct = 100.0 * (1.0 - lcb_from_ap / float(lwl_m))
    return volume, amax, cp, lcb_pct


def family_sac_spread(
    family: str,
    lwl_m: float,
    bwl_m: float,
    tc_m: float,
) -> tuple[tuple[str, float, float], ...]:
    """Measured Cp and LCB of each hull in the family."""
    rows = []
    for hull_id in family_hull_ids(family):
        areas = np.asarray(scaled_hull_areas(hull_id, lwl_m))
        _, _, cp, lcb = sac_coefficients(areas, lwl_m)
        rows.append((hull_id, cp, lcb))
    return tuple(rows)
