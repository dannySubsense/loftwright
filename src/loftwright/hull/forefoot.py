"""Bow profile: local rocker, underwater forefoot blend, straight raked stem.

The stem is a straight line raked ``stem_rake_deg`` from vertical. It
crosses the design waterline at the FP and continues down to
``forefoot_depth_m``. A G2 blend of radius ``forefoot_radius_m`` joins that
stem foot to a locally reshaped rocker. The family rocker stays unchanged
aft of 0.85 LWL. Built LOA is the stem head.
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
DEFAULT_FOREFOOT_DEPTH_M = 0.15
FOREFOOT_DEPTH_RANGE_M = (0.08, 0.36)
# The reshape starts at 0.78 LWL. Starting at 0.85 LWL leaves the family
# rocker too high for a rising-slope curve to meet the underwater blend.
LOCAL_ROCKER_FRACTION_LWL = 0.78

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
FOREFOOT_DEPTH_NOTE = (
    "Default 0.15 m: the earlier forefoot-depth decision. It sits between "
    "the YD-41 turn, which ends at the DWL stem intersection, and the "
    "modern_ends median straight-stem depth of 0.36 m (Solaris 40 0.22, "
    "X4.0 0.35, J/121 0.40, Arcona 415 0.55). Range 0.08-0.36 m."
)


@dataclass(frozen=True)
class BowProfile:
    """Resolved forefoot and stem for one parameter set."""

    x_fp: float
    x_local: float
    x_start: float
    z_start: float
    x_join: float
    z_join: float
    x_head: float
    z_head: float
    radius_m: float
    rake_deg: float
    depth_m: float
    loa_m: float
    rocker_x: tuple[float, ...]
    rocker_z: tuple[float, ...]
    blend_x: tuple[float, ...]
    blend_z: tuple[float, ...]


def _family_rocker(params: HullParameters, x: float) -> tuple[float, float, float]:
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


def _smootherstep(t: float) -> float:
    x = min(1.0, max(0.0, t))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def _quintic_point(
    t: float,
    p0: np.ndarray,
    v0: np.ndarray,
    a0: np.ndarray,
    p1: np.ndarray,
    v1: np.ndarray,
    a1: np.ndarray,
) -> np.ndarray:
    t2 = t * t
    t3 = t2 * t
    t4 = t3 * t
    t5 = t4 * t
    h00 = 1.0 - 10.0 * t3 + 15.0 * t4 - 6.0 * t5
    h10 = t - 6.0 * t3 + 8.0 * t4 - 3.0 * t5
    h20 = 0.5 * t2 - 1.5 * t3 + 1.5 * t4 - 0.5 * t5
    h01 = 10.0 * t3 - 15.0 * t4 + 6.0 * t5
    h11 = -4.0 * t3 + 7.0 * t4 - 3.0 * t5
    h21 = 0.5 * t3 - t4 + 0.5 * t5
    return h00 * p0 + h10 * v0 + h20 * a0 + h01 * p1 + h11 * v1 + h21 * a1


def _integrate_heading(
    start: np.ndarray,
    theta0: float,
    theta1: float,
    kappa0: float,
    peak: float,
    length: float,
    n: int = 301,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Integrate a curvature bump that starts at kappa0 and ends at zero."""
    span = max(float(length), 1e-6)
    s = np.linspace(0.0, span, n)
    t = s / span
    # Smooth bump, zero slope at both ends, plus a linear ease from kappa0 to 0.
    bump = 64.0 * t * t * t * (1.0 - t) * (1.0 - t) * (1.0 - t)
    kappa = kappa0 * (1.0 - t) + peak * bump
    # Force the heading integral to the stem heading by scaling the bump.
    raw = float(np.trapezoid(kappa, s))
    target = theta1 - theta0
    bump_area = float(np.trapezoid(peak * bump, s))
    if abs(bump_area) > 1e-12:
        scale = (target - float(np.trapezoid(kappa0 * (1.0 - t), s))) / bump_area
        kappa = kappa0 * (1.0 - t) + (peak * scale) * bump
    theta = theta0 + np.concatenate([[0.0], np.cumsum(0.5 * (kappa[1:] + kappa[:-1]) * np.diff(s))])
    xs = np.empty(n, dtype=np.float64)
    zs = np.empty(n, dtype=np.float64)
    xs[0] = float(start[0])
    zs[0] = float(start[1])
    for i in range(1, n):
        ds = float(s[i] - s[i - 1])
        xs[i] = xs[i - 1] + 0.5 * (math.cos(theta[i - 1]) + math.cos(theta[i])) * ds
        zs[i] = zs[i - 1] + 0.5 * (math.sin(theta[i - 1]) + math.sin(theta[i])) * ds
    return xs, zs, kappa


def _blend_curve(
    start: np.ndarray,
    slope0: float,
    kappa0: float,
    end: np.ndarray,
    slope1: float,
    radius: float,
) -> tuple[np.ndarray, np.ndarray]:
    """G2 blend whose endpoint is the stem foot and whose end curvature is zero."""
    theta0 = math.atan(slope0)
    theta1 = math.atan(slope1)
    peak = 1.0 / max(radius, 1e-6)

    def endpoint_error(length: float) -> float:
        xs, zs, _k = _integrate_heading(start, theta0, theta1, kappa0, peak, length, n=121)
        return math.hypot(float(xs[-1]) - float(end[0]), float(zs[-1]) - float(end[1]))

    best = 0.28
    best_err = endpoint_error(best)
    for length in np.linspace(0.05, 0.55, 51):
        err = endpoint_error(float(length))
        if err < best_err:
            best_err = err
            best = float(length)
    lo, hi = max(0.04, best - 0.03), best + 0.03
    for _ in range(28):
        m1 = lo + (hi - lo) / 3.0
        m2 = hi - (hi - lo) / 3.0
        if endpoint_error(m1) < endpoint_error(m2):
            hi = m2
        else:
            lo = m1
    # Also vary the peak curvature. Length alone does not always land on the foot.
    best_state = (endpoint_error(0.5 * (lo + hi)), peak, 0.5 * (lo + hi))
    for candidate_peak in np.linspace(0.6 * peak, 1.8 * peak, 7):
        peak_save = peak
        peak = float(candidate_peak)
        err = endpoint_error(0.5 * (lo + hi))
        if err < best_state[0]:
            best_state = (err, peak, 0.5 * (lo + hi))
        peak = peak_save
    peak = best_state[1]
    xs, zs, _k = _integrate_heading(start, theta0, theta1, kappa0, peak, best_state[2])
    return xs, zs


def _local_rocker_curve(
    x0: float,
    z0: float,
    slope0: float,
    x1: float,
    z1: float,
    slope1: float,
    n: int = 241,
) -> tuple[np.ndarray, np.ndarray]:
    """Fair local rocker to the blend start, with non-decreasing slope.

    ``z1`` is unused when the integrated height is the one that keeps the
    slope monotone. The caller reads the arrived height from the curve.
    """
    del z1
    span = max(x1 - x0, 1e-6)
    slope1 = max(slope1, slope0)

    def slope_at(x: float) -> float:
        t = (x - x0) / span
        return slope0 + (slope1 - slope0) * _smootherstep(t)

    xs = np.linspace(x0, x1, n)
    zs = np.empty(n, dtype=np.float64)
    zs[0] = z0
    for i in range(1, n):
        zs[i] = zs[i - 1] + 0.5 * (slope_at(float(xs[i - 1])) + slope_at(float(xs[i]))) * (xs[i] - xs[i - 1])
    return xs, zs


@lru_cache(maxsize=32)
def bow_profile(params: HullParameters) -> BowProfile:
    """Solve the underwater forefoot and the straight stem."""
    from loftwright.hull.boundaries import _BUILDING_CURVES, _CURVE_OVERRIDE, _curves
    from loftwright.hull.parametric import placement_layout, sheer_z

    if _BUILDING_CURVES or _CURVE_OVERRIDE is not None:
        raise RuntimeError("bow profile cannot be solved while family curves are still being built")
    _curves(params, params.section_family)
    layout = placement_layout(params)
    fp = float(layout.x_fp)
    rake = math.radians(float(params.stem_rake_deg))
    depth = float(params.forefoot_depth_m)
    requested_depth = depth
    radius = float(params.forefoot_radius_m)
    x_local = float(layout.x_ap) + LOCAL_ROCKER_FRACTION_LWL * float(params.lwl_m)
    z_local, slope_local, _d2_local = _family_rocker(params, x_local)

    x_join = fp - depth * math.tan(rake)
    z_join = -depth
    slope_join = 1.0 / max(math.tan(rake), 1e-6)
    slope_start = slope_local + 0.09

    def trial_search(slope_try: float, join_x: float):
        found = None
        for x_try in np.linspace(join_x - 0.22, join_x - 0.04, 19):
            item = trial(float(x_try), float(slope_try))
            if found is None or item[0] < found[0]:
                found = (item[0], float(x_try), float(slope_try), item)
        return found

    def trial(x_start: float, slope_start: float) -> tuple[float, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        rocker_x, rocker_z = _local_rocker_curve(
            x_local, z_local, slope_local, x_start, z_join - 0.12, slope_start
        )
        z_start = float(rocker_z[-1])
        slope_end = np.gradient(rocker_z, rocker_x)
        d2_end = np.gradient(slope_end, rocker_x)
        kappa0 = float(d2_end[-1] / (1.0 + float(slope_end[-1]) ** 2) ** 1.5)
        blend_x, blend_z = _blend_curve(
            np.array([x_start, z_start]),
            slope_start,
            kappa0,
            np.array([x_join, z_join]),
            slope_join,
            radius,
        )
        err = math.hypot(float(blend_x[-1]) - x_join, float(blend_z[-1]) - z_join)
        return err, rocker_x, rocker_z, blend_x, blend_z

    best = None
    narrow = trial_search(slope_local + 0.09, x_join)
    if narrow is not None and narrow[0] <= 0.0035:
        best = narrow
    for slope_try in np.linspace(slope_local + 0.01, slope_local + 0.22, 9):
        if best is not None and best[0] <= 0.0035:
            break
        for x_start in np.linspace(x_join - 0.32, x_join - 0.03, 16):
            if float(x_start) <= x_local + 0.25:
                continue
            item = trial(float(x_start), float(slope_try))
            if best is None or item[0] < best[0]:
                best = (item[0], float(x_start), float(slope_try), item)
    if best is not None:
        slope_start = best[2]
        lo = best[1] - 0.015
        hi = best[1] + 0.015
        for _ in range(16):
            m1 = lo + (hi - lo) / 3.0
            m2 = hi - (hi - lo) / 3.0
            if trial(m1, slope_start)[0] < trial(m2, slope_start)[0]:
                hi = m2
            else:
                lo = m1
        x_refined = 0.5 * (lo + hi)
        item = trial(x_refined, slope_start)
        if item[0] < best[0]:
            best = (item[0], x_refined, slope_start, item)
    if best is None or best[0] > 0.0025:
        # A shallow canoe body can leave too little rise for the requested
        # depth. Use the deepest depth that still joins the stem.
        solved = False
        for depth_try in np.arange(requested_depth - 0.01, 0.079, -0.01):
            depth = float(depth_try)
            x_join = fp - depth * math.tan(rake)
            z_join = -depth
            best = None
            for slope_try in np.linspace(slope_local + 0.01, slope_local + 0.22, 9):
                for x_try in np.linspace(x_join - 0.32, x_join - 0.03, 16):
                    if float(x_try) <= x_local + 0.25:
                        continue
                    item = trial(float(x_try), float(slope_try))
                    if best is None or item[0] < best[0]:
                        best = (item[0], float(x_try), float(slope_try), item)
            if best is not None and best[0] <= 0.0025:
                solved = True
                break
        if not solved:
            raise RuntimeError("forefoot blend could not reach the stem foot")
    _err, x_start, slope_start, (_e, rocker_x, rocker_z, blend_x, blend_z) = best
    z_start = float(rocker_z[-1])
    # Rebuild the blend from the finished rocker curvature so the start is G2.
    slope_end = np.gradient(rocker_z, rocker_x)
    # Arc-length curvature at the rocker end, so the blend starts G2.
    hdg0 = math.atan2(float(rocker_z[-1] - rocker_z[-2]), float(rocker_x[-1] - rocker_x[-2]))
    hdg1 = math.atan2(float(rocker_z[-2] - rocker_z[-3]), float(rocker_x[-2] - rocker_x[-3]))
    ds = math.hypot(float(rocker_x[-1] - rocker_x[-2]), float(rocker_z[-1] - rocker_z[-2]))
    kappa0 = (hdg0 - hdg1) / max(ds, 1e-9)
    blend_x, blend_z = _blend_curve(
        np.array([float(x_start), z_start]),
        float(slope_end[-1]),
        kappa0,
        np.array([x_join, z_join]),
        slope_join,
        radius,
    )
    miss = math.hypot(float(blend_x[-1]) - x_join, float(blend_z[-1]) - z_join)
    if miss > 0.0004:
        # The curvature rebuild can move the endpoint. Search the start again
        # with the finished rocker slope and curvature.
        slope_final = float(slope_end[-1])

        def rebuilt(candidate: float):
            rocker_x, rocker_z = _local_rocker_curve(
                x_local, z_local, slope_local, candidate, min(z_join - 0.12, z_local + 0.12), slope_start
            )
            z_here = float(rocker_z[-1])
            slope_here = np.gradient(rocker_z, rocker_x)
            d2_here = np.gradient(slope_here, rocker_x)
            kappa_here = float(d2_here[-1] / (1.0 + float(slope_here[-1]) ** 2) ** 1.5)
            bx, bz = _blend_curve(
                np.array([candidate, z_here]),
                float(slope_here[-1]),
                kappa_here,
                np.array([x_join, z_join]),
                slope_join,
                radius,
            )
            return math.hypot(float(bx[-1]) - x_join, float(bz[-1]) - z_join), rocker_x, rocker_z, bx, bz

        best_rebuild = None
        for candidate in np.linspace(float(x_start) - 0.02, float(x_start) + 0.02, 17):
            item = rebuilt(float(candidate))
            if best_rebuild is None or item[0] < best_rebuild[0]:
                best_rebuild = (item[0], float(candidate), item)
        if best_rebuild is not None and best_rebuild[0] <= miss:
            _miss, x_start, (_e, rocker_x, rocker_z, blend_x, blend_z) = best_rebuild
            z_start = float(rocker_z[-1])
        _ = slope_final
    # Keep the blend strictly increasing in x so the profile stays a graph.
    if np.any(np.diff(blend_x) <= 0.0) or np.any(np.diff(blend_z) <= 0.0):
        raise RuntimeError("forefoot blend is not monotone")

    x_head = fp + float(params.freeboard_bow_m) * math.tan(rake)
    z_head = float(sheer_z(params, x_head))
    for _ in range(8):
        x_head = fp + z_head * math.tan(rake)
        z_head = float(sheer_z(params, x_head))
    return BowProfile(
        x_fp=fp,
        x_local=x_local,
        x_start=float(x_start),
        z_start=float(z_start),
        x_join=float(x_join),
        z_join=float(z_join),
        x_head=float(x_head),
        z_head=float(z_head),
        radius_m=radius,
        rake_deg=float(params.stem_rake_deg),
        depth_m=depth,
        loa_m=float(x_head),
        rocker_x=tuple(float(v) for v in rocker_x),
        rocker_z=tuple(float(v) for v in rocker_z),
        blend_x=tuple(float(v) for v in blend_x),
        blend_z=tuple(float(v) for v in blend_z),
    )


def profile_z(params: HullParameters, x: float) -> float | None:
    """Return the reshaped bow profile, or None aft of 0.85 LWL."""
    bow = bow_profile(params)
    x = float(x)
    if x < bow.x_local - 1e-12:
        return None
    if x <= bow.x_start:
        return float(np.interp(x, bow.rocker_x, bow.rocker_z))
    if x < bow.x_join - 1e-12:
        return float(np.interp(x, bow.blend_x, bow.blend_z))
    rake = math.radians(bow.rake_deg)
    # Stem line crosses the DWL at the FP.
    return float((x - bow.x_fp) / max(math.tan(rake), 1e-9))


def built_loa_m(params: HullParameters) -> float:
    return float(bow_profile(params).loa_m)
