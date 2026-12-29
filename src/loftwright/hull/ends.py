"""Parametric stem, forefoot, and transom for the family loft.

Stem rake, the underwater forefoot, and the transom defaults come from
the modern 37-42 ft ends table. The Sysser forefoot radius belongs to
36-46 deg stems and is not used for the near-plumb class stem. Entry
half-angle stays on the scaled family measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
import math

import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.precedent_sections.ends import load_ends, load_modern_ends
from loftwright.precedent_sections.loader import load_precedent_sections

DEFAULT_SECTION_FAMILY = "modern_performance_cruiser"
FAMILY_HULL_IDS = {
    "modern_performance_cruiser": (
        "dsyhs-sysser-46",
        "dsyhs-sysser-47",
        "dsyhs-sysser-48",
    ),
}


@dataclass(frozen=True)
class StemHandles:
    """Designer handles for the stem profile."""

    rake_from_vertical_deg: float
    forefoot_radius_m: float
    rocker_meet_x_over_lwl: float
    entry_half_angle_deg: float
    near_vertical_depth_m: float = 0.36


@dataclass(frozen=True)
class TransomHandles:
    """Designer handles for a transom stern.

    ``style`` is ``flat``, ``radiused_plan``, ``radiused_section``, or
    ``radiused``. Rake is degrees from vertical, positive when the deck
    edge sits aft of the transom keel.
    """

    style: str = "flat"
    immersion_m: float = 0.04
    rake_deg: float = -4.0
    beam_ratio: float = 0.87
    corner_radius_m: float = 0.08
    plan_radius_m: float = 0.0
    section_radius_m: float = 0.0


def _family_ids(family: str) -> tuple[str, ...]:
    if family in FAMILY_HULL_IDS:
        return FAMILY_HULL_IDS[family]
    ids = tuple(hull.hull_id for hull in load_precedent_sections() if hull.family == family)
    if not ids:
        raise ValueError(f"unknown section family {family!r}")
    return ids


def _measured(row: dict, *keys: str) -> float | None:
    cur: object = row
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    if isinstance(cur, dict):
        value = cur.get("value")
        return None if value is None else float(value)
    return None


@lru_cache(maxsize=16)
def family_stem_handles(family: str = DEFAULT_SECTION_FAMILY, lwl_m: float = 10.8) -> StemHandles:
    """Mean measured stem handles of ``family``, scaled to ``lwl_m``."""
    payload = load_ends()
    by_id = {row["hull_id"]: row for row in payload["hulls"]}
    rakes, radii, meets, entries = [], [], [], []
    for hull_id in _family_ids(family):
        row = by_id.get(hull_id)
        if row is None:
            continue
        rake = _measured(row, "bow", "stem_rake_from_vertical_deg")
        radius = _measured(row, "bow", "forefoot_radius_m_at_10m_lwl")
        meet = _measured(row, "bow", "rocker_meets_stem_x_over_lwl")
        entry = _measured(row, "bow", "dwl_entry_half_angle_deg")
        hull = next(item for item in load_precedent_sections() if item.hull_id == hull_id)
        scale = float(lwl_m) / float(hull.lwl_m)
        if rake is not None:
            rakes.append(rake)
        if radius is not None:
            radii.append(radius * scale)
        if meet is not None:
            meets.append(meet)
        if entry is not None:
            entries.append(entry)
    if not rakes or not radii:
        raise ValueError(f"family {family!r} has no measured stem handles")
    # Stem rake and forefoot follow the modern class table. Entry stays on
    # the scaled family measurement.
    modern = load_modern_ends()["defaults"]
    rake = float(modern["stem_rake_from_vertical_deg"])
    radius = float(sum(radii) / len(radii))
    depth = 0.36
    if family == DEFAULT_SECTION_FAMILY:
        radius = float(modern["forefoot_radius_m"])
        depth = float(modern["stem_near_vertical_depth_m"])
    else:
        rake = float(sum(rakes) / len(rakes))
    return StemHandles(
        rake_from_vertical_deg=rake,
        forefoot_radius_m=radius,
        rocker_meet_x_over_lwl=float(sum(meets) / len(meets)) if meets else 0.92,
        entry_half_angle_deg=float(sum(entries) / len(entries)) if entries else 22.0,
        near_vertical_depth_m=depth,
    )


def blend_stem_handles(a: StemHandles, b: StemHandles, t: float) -> StemHandles:
    w = min(1.0, max(0.0, float(t)))
    return StemHandles(
        rake_from_vertical_deg=(1.0 - w) * a.rake_from_vertical_deg + w * b.rake_from_vertical_deg,
        forefoot_radius_m=(1.0 - w) * a.forefoot_radius_m + w * b.forefoot_radius_m,
        rocker_meet_x_over_lwl=(1.0 - w) * a.rocker_meet_x_over_lwl + w * b.rocker_meet_x_over_lwl,
        entry_half_angle_deg=(1.0 - w) * a.entry_half_angle_deg + w * b.entry_half_angle_deg,
        near_vertical_depth_m=(1.0 - w) * a.near_vertical_depth_m + w * b.near_vertical_depth_m,
    )


def default_transom_handles(params: HullParameters) -> TransomHandles:
    """Transom defaults from the modern class table.

    Beam ratio stays the recorded parameter, which the table sets to the
    median deck beam over BMAX. Immersion, rake, shape, and corner radius
    are the table medians.
    """
    modern = load_modern_ends()["defaults"]
    return TransomHandles(
        style=str(modern["transom_shape"]),
        immersion_m=float(modern["transom_immersion_m"]),
        rake_deg=float(modern["transom_rake_deg"]),
        beam_ratio=float(params.transom_beam_ratio),
        corner_radius_m=float(modern["corner_radius_m"]),
        plan_radius_m=0.0,
        section_radius_m=0.0,
    )


def resolve_stem_handles(
    params: HullParameters,
    *,
    family: str = DEFAULT_SECTION_FAMILY,
    blend_family: str | None = None,
    blend: float = 0.0,
    handles: StemHandles | None = None,
) -> StemHandles:
    if handles is not None:
        base = handles
    else:
        base = family_stem_handles(family, params.lwl_m)
        if blend_family:
            base = blend_stem_handles(base, family_stem_handles(blend_family, params.lwl_m), blend)
    # The class bow overhang carries the table rake. Keep that rake when
    # the stem head can land on it; otherwise use the steepest rake the
    # overhang can carry.
    from loftwright.hull.parametric import hull_layout, sheer_z

    layout = hull_layout(params)
    overhang = max(layout.x_bow - layout.x_fp, 1e-6)
    z_head = sheer_z(params, layout.x_bow)
    max_rake = math.degrees(math.atan(overhang / max(z_head, 1e-6)))
    rake = min(base.rake_from_vertical_deg, max_rake)
    return replace(base, rake_from_vertical_deg=float(rake))


@dataclass(frozen=True)
class StemCurve:
    x_ff: float
    z_ff: float
    slope_ff: float
    radius_m: float
    theta0: float
    theta1: float
    x_arc1: float
    z_arc1: float
    x_head: float
    z_head: float
    slope_stem: float
    rake_deg: float
    x_fp: float
    x_blend: float = 0.0
    blend: tuple[float, float, float, float, float, float] = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


def _rocker_eval(coeff: np.ndarray, u: float, tc: float) -> float:
    a, b, c = (float(v) for v in coeff)
    u = max(float(u), 0.0)
    return -tc + a * u ** 2 + b * u ** 3 + c * u ** 4


def _rocker_slope(coeff: np.ndarray, u: float) -> float:
    a, b, c = (float(v) for v in coeff)
    u = max(float(u), 0.0)
    return 2.0 * a * u + 3.0 * b * u ** 2 + 4.0 * c * u ** 3


def _rocker_curvature(coeff: np.ndarray, u: float) -> float:
    a, b, c = (float(v) for v in coeff)
    u = max(float(u), 0.0)
    return 2.0 * a + 6.0 * b * u + 12.0 * c * u ** 2


def _quintic(blend: tuple[float, float, float, float, float, float], t: float) -> float:
    """Quintic Hermite on t in [0, 1]. blend stores z, dz/dt, d2z/dt2 at both ends."""
    z0, m0, c0, z1, m1, c1 = blend
    t = min(1.0, max(0.0, float(t)))
    # Coefficients of the unique quintic with those end conditions.
    a0 = z0
    a1 = m0
    a2 = 0.5 * c0
    a3 = 10.0 * (z1 - z0) - 6.0 * m0 - 4.0 * m1 - 1.5 * c0 + 0.5 * c1
    a4 = -15.0 * (z1 - z0) + 8.0 * m0 + 7.0 * m1 + 1.5 * c0 - c1
    a5 = 6.0 * (z1 - z0) - 3.0 * m0 - 3.0 * m1 - 0.5 * c0 + 0.5 * c1
    return a0 + a1 * t + a2 * t ** 2 + a3 * t ** 3 + a4 * t ** 4 + a5 * t ** 5


@lru_cache(maxsize=32)
def build_stem_curve(
    params: HullParameters,
    family: str,
    rake_deg: float,
    radius_m: float,
    meet_frac: float,
    fwd_rocker: tuple[float, float, float],
    x_mid: float,
    tc: float,
    x_fp: float,
    x_bow: float,
    z_head: float,
) -> StemCurve:
    """Carry the near-plumb stem through the DWL, then radius into the rocker.

    The stem stays straight at ``rake_deg`` from the head down through the
    DWL and for the class near-vertical depth. A circular arc of the class
    forefoot radius is tangent to that stem and tangent to the family rocker.
    """
    del meet_frac
    coeff = np.asarray(fwd_rocker, dtype=np.float64)
    radius = max(float(radius_m), 0.06)
    rake = max(float(rake_deg), 0.5)
    slope_stem = 1.0 / max(math.tan(math.radians(rake)), 1e-6)
    theta1 = math.atan(slope_stem)
    depth = float(family_stem_handles(family, params.lwl_m).near_vertical_depth_m)

    def _stem_x(z: float) -> float:
        return float(x_fp) + float(z) / slope_stem

    def _curve_at(x_ff: float) -> StemCurve | None:
        z_ff = _rocker_eval(coeff, x_ff - x_mid, tc)
        slope_ff = max(_rocker_slope(coeff, x_ff - x_mid), 0.02)
        theta0 = math.atan(slope_ff)
        if theta1 <= theta0 + 0.02:
            return None
        dx = radius * (math.sin(theta1) - math.sin(theta0))
        dz = radius * (math.cos(theta0) - math.cos(theta1))
        x_arc1 = x_ff + dx
        z_arc1 = z_ff + dz
        # The arc exit must lie on the straight stem that crosses the FP.
        if abs(x_arc1 - _stem_x(z_arc1)) > 0.004:
            return None
        if z_arc1 >= -0.01 or z_arc1 <= -tc + 0.02:
            return None
        return StemCurve(
            x_ff=x_ff,
            z_ff=z_ff,
            slope_ff=slope_ff,
            radius_m=radius,
            theta0=theta0,
            theta1=theta1,
            x_arc1=x_arc1,
            z_arc1=z_arc1,
            x_head=float(x_bow),
            z_head=float(z_head),
            slope_stem=slope_stem,
            rake_deg=rake,
            x_fp=float(x_fp),
        )

    # The class depth is the target. The family rocker is shallower than
    # that depth plus the arc drop, and lowering the rocker to force the
    # class depth puts a hook in the keel. Search the depth that lands the
    # tangent arc on the family rocker, preferring the class depth when it fits.
    best = None
    best_err = 1e9
    for trial in np.linspace(0.08, max(depth, 0.08), 49):
        z_arc1 = -float(trial)
        x_arc1 = _stem_x(z_arc1)
        theta0 = math.atan(0.09)
        for _ in range(10):
            dx = radius * (math.sin(theta1) - math.sin(theta0))
            dz = radius * (math.cos(theta0) - math.cos(theta1))
            x_ff = x_arc1 - dx
            slope_ff = max(_rocker_slope(coeff, x_ff - x_mid), 0.02)
            theta0 = math.atan(slope_ff)
        dx = radius * (math.sin(theta1) - math.sin(theta0))
        dz = radius * (math.cos(theta0) - math.cos(theta1))
        x_ff = x_arc1 - dx
        z_ff = z_arc1 - dz
        z_rock = _rocker_eval(coeff, x_ff - x_mid, tc)
        err = abs(z_ff - z_rock) + 0.15 * abs(float(trial) - depth)
        if err < best_err and x_ff > x_mid + 0.4 * params.lwl_m:
            best_err = err
            best = (x_ff, z_rock, math.tan(theta0), theta0, x_arc1, z_arc1)
    if best is None:
        x_ff = float(x_fp) - radius
        best = (
            x_ff,
            _rocker_eval(coeff, x_ff - x_mid, tc),
            max(_rocker_slope(coeff, x_ff - x_mid), 0.02),
            math.atan(0.09),
            float(x_fp),
            0.0,
        )
    x_ff, z_ff, slope_ff, theta0, x_arc1, z_arc1 = best
    return StemCurve(
        x_ff=float(x_ff),
        z_ff=float(z_ff),
        slope_ff=float(slope_ff),
        radius_m=radius,
        theta0=float(theta0),
        theta1=theta1,
        x_arc1=float(x_arc1),
        z_arc1=float(z_arc1),
        x_head=float(x_bow),
        z_head=float(z_head),
        slope_stem=slope_stem,
        rake_deg=rake,
        x_fp=float(x_fp),
    )


def _stem_z_raw(curve: StemCurve, coeff: np.ndarray, x_mid: float, tc: float, x: float) -> float:
    if x <= curve.x_ff:
        return _rocker_eval(coeff, x - x_mid, tc)
    if x <= curve.x_arc1:
        # Invert the arc by angle. theta grows with arc length.
        # Use a short search on theta.
        target_x = float(x)
        lo, hi = curve.theta0, curve.theta1
        for _ in range(28):
            mid = 0.5 * (lo + hi)
            xx = curve.x_ff + curve.radius_m * (math.sin(mid) - math.sin(curve.theta0))
            if xx < target_x:
                lo = mid
            else:
                hi = mid
        theta = 0.5 * (lo + hi)
        return curve.z_ff + curve.radius_m * (math.cos(curve.theta0) - math.cos(theta))
    # Straight stem at the table rake, through the FP and on to the head.
    return curve.z_arc1 + (float(x) - curve.x_arc1) * curve.slope_stem


def stem_z(curve: StemCurve, coeff: np.ndarray, x_mid: float, tc: float, x: float, x_bow: float) -> float:
    z = _stem_z_raw(curve, coeff, x_mid, tc, min(float(x), curve.x_head))
    if float(x) >= x_bow - 1e-12:
        return curve.z_head
    if float(x) > curve.x_head:
        # Ease the last millimetres onto the true stem head if the landing
        # missed LOA by a small amount.
        t = (float(x) - curve.x_head) / max(x_bow - curve.x_head, 1e-9)
        return (1.0 - t) * z + t * curve.z_head
    return z


def transom_x(handles: TransomHandles, z: float, z_keel: float, z_sheer: float, x_stern: float = 0.0) -> float:
    """Longitudinal position of the transom at height ``z``."""
    rise = max(z_sheer - z_keel, 1e-6)
    t = min(1.0, max(0.0, (float(z) - z_keel) / rise))
    rake = math.radians(handles.rake_deg)
    x = float(x_stern) + math.tan(rake) * (float(z) - z_keel)
    if handles.style in {"radiused_section", "radiused"} and handles.section_radius_m > 1e-6:
        # Gentle circular bulge, zero at keel and sheer.
        bulge = handles.section_radius_m * (1.0 - math.cos(math.pi * t)) * 0.5
        x -= bulge
    return x


def transom_half_beam_scale(handles: TransomHandles, y: float, y_max: float) -> float:
    """Plan radius: pull the transom edge aft on a circular plan curve.

    Returns the x offset, positive aft, at half-breadth ``y``.
    """
    if handles.style not in {"radiused_plan", "radiused"} or handles.plan_radius_m <= 1e-6 or y_max <= 1e-9:
        return 0.0
    yy = min(abs(float(y)), float(y_max))
    radius = max(handles.plan_radius_m, y_max + 1e-6)
    # Circle through the centreline and the transom corners.
    inside = max(radius * radius - yy * yy, 0.0)
    return float(radius - math.sqrt(inside))
