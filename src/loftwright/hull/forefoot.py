"""Bow profile: unchanged rocker, forefoot blend, straight raked stem.

The stem is a straight line raked ``stem_rake_deg`` from vertical. The
family rocker stays unchanged aft of the blend. The blend has the same
end points as a circular fillet of radius R, and its curvature eases from
the rocker curvature to zero, so the joins are curvature-continuous. The
blend crosses the design waterline at the FP. Built LOA is the stem head.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math

import numpy as np

from loftwright.domain.hull import HullParameters

DEFAULT_STEM_RAKE_DEG = 6.0
STEM_RAKE_RANGE_DEG = (0.0, 15.0)
DEFAULT_FOREFOOT_RADIUS_M = 0.18
FOREFOOT_RADIUS_RANGE_M = (0.08, 0.28)

STEM_RAKE_NOTE = (
    "Default 6 deg from vertical: the modern_ends median of the measurable "
    "performance-cruiser stems (Arcona 415 5, X4.0 6, Solaris 40 2, J/121 1) "
    "and the earlier owner decision. YD-41 measures 2.9 +/- 1.5 deg, inside "
    "that near-plumb band. Hallberg-Rassy 370 at 25 deg is the heavy-bound "
    "outlier and is not the default."
)
FOREFOOT_RADIUS_NOTE = (
    "Default 0.18 m: YD-41 circle fit 0.20 m scaled by 10.80/11.90. "
    "Range 0.08-0.28 m covers the modern_ends radii 0.08-0.16 m and the "
    "YD-41 measurement uncertainty."
)


@dataclass(frozen=True)
class BowProfile:
    """Resolved forefoot and stem for one parameter set."""

    x_fp: float
    x_start: float
    z_start: float
    x_join: float
    z_join: float
    x_head: float
    z_head: float
    radius_m: float
    rake_deg: float
    loa_m: float
    blend_x: tuple[float, ...]
    blend_z: tuple[float, ...]


def _rocker_eval(params: HullParameters, x: float) -> tuple[float, float, float]:
    from loftwright.hull.boundaries import _curves, _eval_rocker
    from loftwright.hull.parametric import placement_layout

    layout = placement_layout(params)
    curves = _curves(params, params.section_family)
    x_mid = float(curves["x_mid"][0])
    tc = float(curves["tc"][0])
    coeff = curves["fwd_rocker"]
    u = max(float(x) - x_mid, 0.0)
    z = float(_eval_rocker(coeff, u, tc))
    a, b, c = (float(v) for v in coeff)
    slope = 2.0 * a * u + 3.0 * b * u * u + 4.0 * c * u * u * u
    d2 = 2.0 * a + 6.0 * b * u + 12.0 * c * u * u
    if float(x) <= layout.x_ap:
        z = float(_eval_rocker(curves["aft_rocker"], x_mid - max(float(x), layout.x_stern), tc))
    return z, slope, d2


def _center(params: HullParameters, x: float, radius: float) -> tuple[float, float, float, float]:
    z, slope, _d2 = _rocker_eval(params, x)
    theta = math.atan(slope)
    return x - radius * math.sin(theta), z + radius * math.cos(theta), z, slope


def _find_start(params: HullParameters, radius: float, rake_deg: float, stem_dwl_x: float) -> float | None:
    from loftwright.hull.parametric import placement_layout

    fp = float(placement_layout(params).x_fp)
    rake = math.radians(rake_deg)

    def gap(x: float) -> float:
        cx, cz, _z, _s = _center(params, x, radius)
        dist = ((cx - stem_dwl_x) - cz * math.tan(rake)) * math.cos(rake)
        return abs(dist) - radius

    x = fp - 1.4
    prev_x = x
    prev = gap(x)
    while x <= fp - 0.002:
        x += 0.004
        cur = gap(x)
        if prev * cur <= 0.0:
            a, fa = prev_x, prev
            b = x
            for _ in range(40):
                m = 0.5 * (a + b)
                fm = gap(m)
                if fa * fm <= 0.0:
                    b = m
                else:
                    a, fa = m, fm
            return 0.5 * (a + b)
        prev_x, prev = x, cur
    return None


def _stem_tangency(
    cx: float, cz: float, radius: float, stem_dwl_x: float, rake_deg: float
) -> tuple[float, float]:
    rake = math.radians(rake_deg)
    ux, uz = math.sin(rake), math.cos(rake)
    t = (cx - stem_dwl_x) * ux + cz * uz
    px, pz = stem_dwl_x + t * ux, t * uz
    dx, dz = px - cx, pz - cz
    n = math.hypot(dx, dz)
    return cx + radius * dx / n, cz + radius * dz / n


def _integrate_blend(
    start_x: float,
    start_z: float,
    theta0: float,
    theta1: float,
    kappa0: float,
    length: float,
    n: int = 401,
) -> tuple[np.ndarray, np.ndarray]:
    """Heading cubic: curvature eases from the rocker value to zero."""
    span = max(float(length), 1e-6)
    matrix = np.array([[span * span, span ** 3], [2.0 * span, 3.0 * span * span]], dtype=np.float64)
    rhs = np.array([theta1 - theta0 - kappa0 * span, -kappa0], dtype=np.float64)
    c2, c3 = np.linalg.solve(matrix, rhs)
    s = np.linspace(0.0, span, n)
    theta = theta0 + kappa0 * s + float(c2) * s * s + float(c3) * s * s * s
    ds = span / (n - 1)
    xs = np.empty(n, dtype=np.float64)
    zs = np.empty(n, dtype=np.float64)
    xs[0] = start_x
    zs[0] = start_z
    for i in range(1, n):
        xs[i] = xs[i - 1] + 0.5 * (math.cos(theta[i - 1]) + math.cos(theta[i])) * ds
        zs[i] = zs[i - 1] + 0.5 * (math.sin(theta[i - 1]) + math.sin(theta[i])) * ds
    return xs, zs


def _blend_for_stem(params: HullParameters, stem_dwl_x: float) -> tuple[np.ndarray, np.ndarray, float] | None:
    radius = float(params.forefoot_radius_m)
    rake = float(params.stem_rake_deg)
    start = _find_start(params, radius, rake, stem_dwl_x)
    if start is None:
        return None
    cx, cz, z0, slope0 = _center(params, start, radius)
    target_x, target_z = _stem_tangency(cx, cz, radius, stem_dwl_x, rake)
    _z, _s, d2 = _rocker_eval(params, start)
    theta0 = math.atan(slope0)
    theta1 = 0.5 * math.pi - math.radians(rake)
    kappa0 = d2 / (1.0 + slope0 * slope0) ** 1.5

    def endpoint_error(length: float) -> float:
        xs, zs = _integrate_blend(start, z0, theta0, theta1, kappa0, length, n=81)
        return math.hypot(float(xs[-1]) - target_x, float(zs[-1]) - target_z)

    best_l = 0.20
    best_err = endpoint_error(best_l)
    for length in np.linspace(0.08, 0.50, 43):
        err = endpoint_error(float(length))
        if err < best_err:
            best_err = err
            best_l = float(length)
    lo, hi = max(0.05, best_l - 0.02), best_l + 0.02
    for _ in range(24):
        m1 = lo + (hi - lo) / 3.0
        m2 = hi - (hi - lo) / 3.0
        if endpoint_error(m1) < endpoint_error(m2):
            hi = m2
        else:
            lo = m1
    xs, zs = _integrate_blend(start, z0, theta0, theta1, kappa0, 0.5 * (lo + hi))
    return xs, zs, float(start)


def _dwl_crossing(xs: np.ndarray, zs: np.ndarray) -> float | None:
    hits = np.where(zs >= 0.0)[0]
    if len(hits) == 0 or hits[0] == 0:
        return None
    i = int(hits[0])
    z0, z1 = float(zs[i - 1]), float(zs[i])
    if abs(z1 - z0) <= 1e-12:
        return float(xs[i])
    t = (0.0 - z0) / (z1 - z0)
    return float(xs[i - 1] + t * (xs[i] - xs[i - 1]))


@lru_cache(maxsize=32)
def bow_profile(params: HullParameters) -> BowProfile:
    """Solve the blend and stem so the profile meets the DWL at the FP."""
    from loftwright.hull.boundaries import _curves
    from loftwright.hull.parametric import placement_layout

    # Finish the rocker curves before solving the fillet. The curve build
    # evaluates the polynomial rocker, not this profile.
    from loftwright.hull.boundaries import _BUILDING_CURVES, _CURVE_OVERRIDE

    if _BUILDING_CURVES or _CURVE_OVERRIDE is not None:
        raise RuntimeError("bow profile cannot be solved while family curves are still being built")
    _curves(params, params.section_family)
    fp = float(placement_layout(params).x_fp)
    lo, hi = fp - 0.02, fp + 0.30
    solved = None
    for _ in range(28):
        stem = 0.5 * (lo + hi)
        blend = _blend_for_stem(params, stem)
        if blend is None or blend[2] > fp - 0.008:
            hi = stem
            continue
        xs, zs, start = blend
        cross = _dwl_crossing(xs, zs)
        if cross is None:
            hi = stem
            continue
        solved = (xs, zs, start, cross)
        if cross < fp:
            lo = stem
        else:
            hi = stem
    if solved is None:
        raise RuntimeError("forefoot blend could not be joined to the rocker and stem")
    xs, zs, start, _cross = solved
    from loftwright.hull.parametric import sheer_z

    rake = math.radians(float(params.stem_rake_deg))
    x_join = float(xs[-1])
    z_join = float(zs[-1])
    # The stem head meets the unchanged sheer. Iterate because sheer height
    # depends on the head station.
    x_head = x_join + (float(params.freeboard_bow_m) - z_join) * math.tan(rake)
    z_head = float(sheer_z(params, x_head))
    for _ in range(8):
        x_head = x_join + (z_head - z_join) * math.tan(rake)
        z_head = float(sheer_z(params, x_head))
    return BowProfile(
        x_fp=fp,
        x_start=float(start),
        z_start=float(zs[0]),
        x_join=x_join,
        z_join=z_join,
        x_head=float(x_head),
        z_head=z_head,
        radius_m=float(params.forefoot_radius_m),
        rake_deg=float(params.stem_rake_deg),
        loa_m=float(x_head),
        blend_x=tuple(float(v) for v in xs),
        blend_z=tuple(float(v) for v in zs),
    )


def profile_z(params: HullParameters, x: float) -> float | None:
    """Return the bow profile height forward of the blend start, else None."""
    bow = bow_profile(params)
    x = float(x)
    if x < bow.x_start - 1e-12:
        return None
    if x <= bow.x_join:
        return float(np.interp(x, bow.blend_x, bow.blend_z))
    rake = math.radians(bow.rake_deg)
    return float(bow.z_join + (x - bow.x_join) / max(math.tan(rake), 1e-9))


def built_loa_m(params: HullParameters) -> float:
    return float(bow_profile(params).loa_m)
