"""Bow profile: local rocker, forefoot fillet, straight raked stem.

The stem line passes through the FP on the DWL and is raked
``stem_rake_deg`` from vertical. ``forefoot_depth_m`` is the depth of P,
the intersection of that stem line and the rocker tangent. The fillet
starts one tangent length back along the rocker and ends one tangent
length up the stem. A clothoid-arc-clothoid turns through the same angle
as the circular fillet of radius ``forefoot_radius_m``, with curvature
zero at both ends.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
import warnings

import numpy as np

from loftwright.domain.hull import HullParameters

DEFAULT_STEM_RAKE_DEG = 6.0
STEM_RAKE_RANGE_DEG = (0.0, 15.0)
DEFAULT_FOREFOOT_RADIUS_M = 0.18
FOREFOOT_RADIUS_RANGE_M = (0.08, 0.28)
DEFAULT_FOREFOOT_DEPTH_M = 0.15
FOREFOOT_DEPTH_RANGE_M = (0.08, 0.36)
# 0.85 LWL keeps the reshape local. The quintic rocker can still reach the
# fillet tangent point from there.
LOCAL_ROCKER_FRACTION_LWL = 0.85
# Reference approach heading. Stem heading is 84 deg, so the turn is 75 deg.
APPROACH_HEADING_DEG = 9.0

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
    "Default 0.15 m: the earlier forefoot-depth decision, taken as the depth "
    "of the stem-rocker intersection P. Range 0.08-0.36 m."
)


REASON_NO_ROCKER_HEADING = "no rocker heading"
REASON_ROCKER_CANNOT_REACH = "the rocker can't reach the fillet"
REASON_FILLET_NOT_JOINED = "the fillet could not be joined to the stem"


@dataclass(frozen=True)
class BowHandleNotice:
    """One designer handle the bow solver could not keep."""

    parameter: str
    requested: float
    used: float
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "parameter": self.parameter,
            "requested": self.requested,
            "used": self.used,
            "reason": self.reason,
            "message": str(self),
        }

    def __str__(self) -> str:
        return (
            f"{self.parameter} requested {self.requested} but the bow solver "
            f"used {self.used}: {self.reason}"
        )


class BowHandleWarning(UserWarning):
    """Structured warning for a bow handle the solver had to change."""

    def __init__(self, notice: BowHandleNotice) -> None:
        self.parameter = notice.parameter
        self.requested = notice.requested
        self.used = notice.used
        self.reason = notice.reason
        self.notice = notice
        super().__init__(str(notice))


@dataclass(frozen=True)
class BowProfile:
    """Resolved forefoot and stem for one parameter set."""

    x_fp: float
    x_local: float
    x_start: float
    z_start: float
    x_join: float
    z_join: float
    x_p: float
    z_p: float
    x_head: float
    z_head: float
    radius_m: float
    min_radius_m: float
    tangent_m: float
    turn_deg: float
    arc_length_m: float
    analytic_arc_length_m: float
    rake_deg: float
    depth_m: float
    loa_m: float
    rocker_x: tuple[float, ...]
    rocker_z: tuple[float, ...]
    blend_x: tuple[float, ...]
    blend_z: tuple[float, ...]
    requested_depth_m: float
    requested_radius_m: float
    requested_rake_deg: float
    warnings: tuple[BowHandleNotice, ...]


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


def _quintic(
    x: float,
    x0: float,
    x1: float,
    z0: float,
    s0: float,
    c0: float,
    z1: float,
    s1: float,
    c1: float,
) -> float:
    span = max(x1 - x0, 1e-9)
    t = min(1.0, max(0.0, (x - x0) / span))
    zp0, zp1 = s0 * span, s1 * span
    zpp0, zpp1 = c0 * span * span, c1 * span * span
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
    return h00 * z0 + h10 * zp0 + h20 * zpp0 + h01 * z1 + h11 * zp1 + h21 * zpp1


def _clothoid_arc_clothoid(
    start: tuple[float, float],
    theta0: float,
    theta1: float,
    radius_min: float,
    clothoid_turn: float,
    n: int = 481,
) -> tuple[np.ndarray, np.ndarray, float] | None:
    """Symmetric clothoid, circular arc, clothoid. Curvature is zero at both ends."""
    delta = theta1 - theta0
    if clothoid_turn <= 0.0 or 2.0 * clothoid_turn > delta + 1e-12:
        return None
    lc = 2.0 * radius_min * clothoid_turn
    arc_turn = delta - 2.0 * clothoid_turn
    larc = radius_min * arc_turn
    length = 2.0 * lc + larc
    s = np.linspace(0.0, length, n)
    kappa = np.empty(n, dtype=np.float64)
    for i, si in enumerate(s):
        if si <= lc:
            kappa[i] = (si / lc) / radius_min
        elif si <= lc + larc:
            kappa[i] = 1.0 / radius_min
        else:
            kappa[i] = max(0.0, (1.0 - (si - lc - larc) / lc) / radius_min)
    theta = theta0 + np.concatenate([[0.0], np.cumsum(0.5 * (kappa[1:] + kappa[:-1]) * np.diff(s))])
    xs = np.empty(n, dtype=np.float64)
    zs = np.empty(n, dtype=np.float64)
    xs[0], zs[0] = start
    for i in range(1, n):
        ds = float(s[i] - s[i - 1])
        xs[i] = xs[i - 1] + 0.5 * (math.cos(theta[i - 1]) + math.cos(theta[i])) * ds
        zs[i] = zs[i - 1] + 0.5 * (math.sin(theta[i - 1]) + math.sin(theta[i])) * ds
    return xs, zs, float(length)


def _fillet_endpoint(
    start: tuple[float, float],
    theta0: float,
    theta1: float,
    radius_min: float,
    clothoid_turn: float,
) -> tuple[float, float] | None:
    built = _clothoid_arc_clothoid(start, theta0, theta1, radius_min, clothoid_turn, n=161)
    if built is None:
        return None
    xs, zs, _length = built
    return float(xs[-1]), float(zs[-1])


def _solve_fillet(
    start: tuple[float, float],
    end: tuple[float, float],
    theta0: float,
    theta1: float,
    radius: float,
) -> tuple[np.ndarray, np.ndarray, float, float, float] | None:
    """Land the clothoid blend on the stem tangent point with a continuous solve."""
    delta = theta1 - theta0
    r_lo, r_hi = 0.80 * radius, radius
    t_lo, t_hi = 0.02 * delta, 0.49 * delta
    # Fixed seeds, then a Newton solve. The seeds do not change with the
    # handle values, so a small handle step cannot jump to another grid node.
    seeds = ((0.92 * radius, 0.05 * delta), (0.88 * radius, 0.08 * delta), (0.96 * radius, 0.12 * delta))
    radius_min = None
    clothoid_turn = None
    for seed_r, seed_t in seeds:
        if _newton_fillet(start, end, theta0, theta1, seed_r, seed_t, r_lo, r_hi, t_lo, t_hi) is not None:
            radius_min, clothoid_turn = _newton_fillet(
                start, end, theta0, theta1, seed_r, seed_t, r_lo, r_hi, t_lo, t_hi
            )
            break
    if radius_min is None or clothoid_turn is None:
        return None
    built = _clothoid_arc_clothoid(start, theta0, theta1, radius_min, clothoid_turn, n=481)
    if built is None:
        return None
    xs, zs, length = built
    err = math.hypot(float(xs[-1]) - end[0], float(zs[-1]) - end[1])
    if err > 5.0e-5:
        return None
    analytic = clothoid_turn * 2.0 * radius_min + radius_min * (delta - 2.0 * clothoid_turn)
    return xs, zs, float(radius_min), float(length), float(analytic)


def _newton_fillet(
    start: tuple[float, float],
    end: tuple[float, float],
    theta0: float,
    theta1: float,
    radius_min: float,
    clothoid_turn: float,
    r_lo: float,
    r_hi: float,
    t_lo: float,
    t_hi: float,
) -> tuple[float, float] | None:
    delta = theta1 - theta0
    radius = r_hi
    for _ in range(18):
        here = _fillet_endpoint(start, theta0, theta1, radius_min, clothoid_turn)
        if here is None:
            return None
        rx = here[0] - end[0]
        rz = here[1] - end[1]
        if math.hypot(rx, rz) <= 1e-7:
            break
        dr = 1e-4 * radius
        dt = 1e-4 * delta
        plus_r = _fillet_endpoint(start, theta0, theta1, min(r_hi, radius_min + dr), clothoid_turn)
        plus_t = _fillet_endpoint(start, theta0, theta1, radius_min, min(t_hi, clothoid_turn + dt))
        if plus_r is None or plus_t is None:
            return None
        j11 = (plus_r[0] - here[0]) / dr
        j21 = (plus_r[1] - here[1]) / dr
        j12 = (plus_t[0] - here[0]) / dt
        j22 = (plus_t[1] - here[1]) / dt
        det = j11 * j22 - j12 * j21
        if abs(det) < 1e-14:
            return None
        step_r = (j22 * rx - j12 * rz) / det
        step_t = (-j21 * rx + j11 * rz) / det
        radius_min = min(r_hi, max(r_lo, radius_min - step_r))
        clothoid_turn = min(t_hi, max(t_lo, clothoid_turn - step_t))
    here = _fillet_endpoint(start, theta0, theta1, radius_min, clothoid_turn)
    if here is None:
        return None
    if math.hypot(here[0] - end[0], here[1] - end[1]) > 5.0e-5:
        return None
    return float(radius_min), float(clothoid_turn)


def _smootherstep(t: float) -> float:
    x = min(1.0, max(0.0, t))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def _rocker_curve(
    params: HullParameters,
    x_local: float,
    x_start: float,
    z_start: float,
    slope_start: float,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Quintic rocker, G2 with the family rocker at x_local and flat at the fillet."""
    z0, s0, c0 = _family_rocker(params, x_local)
    if x_start <= x_local + 0.20 or slope_start + 1e-6 < s0:
        return None
    xs = np.linspace(x_local, x_start, 241)
    zs = np.array(
        [
            _quintic(float(x), x_local, x_start, z0, s0, c0, z_start, slope_start, 0.0)
            for x in xs
        ],
        dtype=np.float64,
    )
    zs[0] = z0
    zs[-1] = z_start
    if np.any(np.diff(zs) < -1e-6):
        return None
    return xs, zs


def _rocker_to_fillet(
    params: HullParameters,
    x_local: float,
    x_start: float,
    z_start: float,
    slope_start: float,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Local rocker with non-decreasing slope, arriving at the fillet start."""
    return _rocker_curve(params, x_local, x_start, z_start, slope_start)


def _solve_heading(
    params: HullParameters,
    x_local: float,
    x_p: float,
    z_p: float,
    radius: float,
    theta_stem: float,
) -> float | None:
    """Choose the rocker heading whose rising-slope curve meets the fillet start."""

    def miss(heading_deg: float) -> float | None:
        theta = math.radians(heading_deg)
        delta = theta_stem - theta
        if delta <= math.radians(20.0):
            return None
        tangent = radius * math.tan(0.5 * delta)
        x_start = x_p - tangent * math.cos(theta)
        z_start = z_p - tangent * math.sin(theta)
        z0, s0, _c0 = _family_rocker(params, x_local)
        if x_start <= x_local + 0.20 or math.tan(theta) + 1e-6 < s0:
            return None
        span = x_start - x_local
        xs = np.linspace(x_local, x_start, 241)
        z = z0
        for i in range(1, len(xs)):
            t0 = (xs[i - 1] - x_local) / span
            t1 = (xs[i] - x_local) / span
            slope0 = s0 + (math.tan(theta) - s0) * _smootherstep(t0)
            slope1 = s0 + (math.tan(theta) - s0) * _smootherstep(t1)
            z += 0.5 * (slope0 + slope1) * (xs[i] - xs[i - 1])
        if _rocker_curve(params, x_local, x_start, z_start, math.tan(theta)) is None:
            return None
        return float(z) - z_start

    lo, hi = 4.0, 18.0
    samples = []
    for heading in np.linspace(lo, hi, 15):
        value = miss(float(heading))
        if value is not None:
            samples.append((float(heading), value))
    bracket = None
    for (h0, m0), (h1, m1) in zip(samples, samples[1:]):
        if m0 == 0.0:
            return h0
        if m0 * m1 <= 0.0:
            bracket = (h0, h1)
            break
    if bracket is None:
        return None
    a, b = bracket
    for _ in range(24):
        mid = 0.5 * (a + b)
        ma = miss(a)
        mm = miss(mid)
        if ma is None or mm is None:
            return None
        if ma * mm <= 0.0:
            b = mid
        else:
            a = mid
    return 0.5 * (a + b)


def _try_depth(
    params: HullParameters,
    *,
    fp: float,
    x_local: float,
    rake: float,
    radius: float,
    theta_stem: float,
    depth_try: float,
) -> tuple[tuple[object, ...] | None, str | None]:
    """Solve one forefoot depth. Return the join, or the reason it failed."""
    x_p = fp - depth_try * math.tan(rake)
    z_p = -depth_try
    heading_deg = _solve_heading(params, x_local, x_p, z_p, radius, theta_stem)
    if heading_deg is None:
        return None, REASON_NO_ROCKER_HEADING
    theta_rocker = math.radians(heading_deg)
    delta = theta_stem - theta_rocker
    tangent = radius * math.tan(0.5 * delta)
    x_start = x_p - tangent * math.cos(theta_rocker)
    z_start = z_p - tangent * math.sin(theta_rocker)
    x_join = x_p + tangent * math.sin(rake)
    z_join = z_p + tangent * math.cos(rake)
    rocker = _rocker_to_fillet(params, x_local, x_start, z_start, math.tan(theta_rocker))
    if rocker is None:
        return None, REASON_ROCKER_CANNOT_REACH
    fillet = _solve_fillet(
        (x_start, z_start),
        (x_join, z_join),
        theta_rocker,
        theta_stem,
        radius,
    )
    if fillet is None:
        return None, REASON_FILLET_NOT_JOINED
    return (
        depth_try,
        x_p,
        z_p,
        x_start,
        z_start,
        x_join,
        z_join,
        tangent,
        delta,
        rocker,
        fillet,
    ), None


@lru_cache(maxsize=32)
def _solve_bow_profile(params: HullParameters) -> BowProfile:
    """Build the rocker, the forefoot fillet, and the straight stem."""
    from loftwright.hull.boundaries import _BUILDING_CURVES, _CURVE_OVERRIDE, _curves
    from loftwright.hull.parametric import placement_layout, sheer_z

    if _BUILDING_CURVES or _CURVE_OVERRIDE is not None:
        raise RuntimeError("bow profile cannot be solved while family curves are still being built")
    _curves(params, params.section_family)
    layout = placement_layout(params)
    requested_rake = float(params.stem_rake_deg)
    requested_depth = float(params.forefoot_depth_m)
    requested_radius = float(params.forefoot_radius_m)
    # Rake and radius are used as requested. Out-of-range values are rejected
    # by HullParameters; the solver does not clamp or replace them.
    rake_deg = requested_rake
    radius = requested_radius
    rake = math.radians(rake_deg)
    x_local = float(layout.x_ap) + LOCAL_ROCKER_FRACTION_LWL * float(params.lwl_m)
    theta_stem = 0.5 * math.pi - rake
    # LOA is the envelope. The stem head stays on params.loa_m, and the
    # straight stem crosses the DWL wherever that rake and sheer put it.
    x_head = float(params.loa_m)
    z_head = float(sheer_z(params, x_head))
    fp = x_head - z_head * math.tan(rake)
    if fp <= x_local + 0.30:
        raise RuntimeError(
            f"stem rake {rake_deg} deg cannot land the stem head on LOA {x_head} m: "
            f"the DWL crossing {fp:.4f} m is not forward of the blend at {x_local:.4f} m"
        )

    def solve_depth(depth_try: float):
        return _try_depth(
            params,
            fp=fp,
            x_local=x_local,
            rake=rake,
            radius=radius,
            theta_stem=theta_stem,
            depth_try=float(depth_try),
        )

    solved, requested_failure = solve_depth(requested_depth)
    if solved is None:
        # Deepest feasible depth at or below the request. Feasibility is
        # monotone on this stem: a depth that fails stays failed when deepened.
        lo = float(FOREFOOT_DEPTH_RANGE_M[0])
        hi = float(requested_depth)
        solved, low_reason = solve_depth(lo)
        if solved is None:
            raise RuntimeError(
                "forefoot fillet could not be joined to the rocker and stem"
                + (f": {low_reason}" if low_reason else "")
            )
        while hi - lo > 1.0e-4:
            mid = 0.5 * (lo + hi)
            candidate, _reason = solve_depth(mid)
            if candidate is None:
                hi = mid
            else:
                lo = mid
                solved = candidate
    if solved is None:
        raise RuntimeError("forefoot fillet could not be joined to the rocker and stem")

    depth, x_p, z_p, x_start, z_start, x_join, z_join, tangent, delta, rocker, fillet = solved
    rocker_x, rocker_z = rocker
    blend_x, blend_z, radius_min, arc_length, analytic = fillet
    # Land the blend on the stem line through the FP so the DWL crossing stays put.
    blend_x = np.asarray(blend_x, dtype=np.float64)
    blend_z = np.asarray(blend_z, dtype=np.float64)
    blend_x[-1] = float(x_join)
    blend_z[-1] = float(z_join)
    if np.any(np.diff(blend_x) <= 0.0) or np.any(np.diff(blend_z) <= 0.0):
        raise RuntimeError("forefoot fillet is not monotone")

    return BowProfile(
        x_fp=fp,
        x_local=x_local,
        x_start=float(x_start),
        z_start=float(z_start),
        x_join=float(x_join),
        z_join=float(z_join),
        x_p=float(x_p),
        z_p=float(z_p),
        x_head=float(x_head),
        z_head=float(z_head),
        radius_m=radius,
        min_radius_m=float(radius_min),
        tangent_m=float(tangent),
        turn_deg=float(math.degrees(delta)),
        arc_length_m=float(arc_length),
        analytic_arc_length_m=float(analytic),
        rake_deg=rake_deg,
        depth_m=float(depth),
        loa_m=float(x_head),
        rocker_x=tuple(float(v) for v in rocker_x),
        rocker_z=tuple(float(v) for v in rocker_z),
        blend_x=tuple(float(v) for v in blend_x),
        blend_z=tuple(float(v) for v in blend_z),
        requested_depth_m=requested_depth,
        requested_radius_m=requested_radius,
        requested_rake_deg=requested_rake,
        warnings=_handle_notices(
            requested_depth=requested_depth,
            used_depth=float(depth),
            requested_failure=requested_failure,
            requested_radius=requested_radius,
            used_radius=radius,
            requested_rake=requested_rake,
            used_rake=rake_deg,
        ),
    )


def _handle_notices(
    *,
    requested_depth: float,
    used_depth: float,
    requested_failure: str | None,
    requested_radius: float,
    used_radius: float,
    requested_rake: float,
    used_rake: float,
) -> tuple[BowHandleNotice, ...]:
    notices: list[BowHandleNotice] = []
    if abs(used_depth - requested_depth) > 1e-12:
        notices.append(
            BowHandleNotice(
                parameter="forefoot_depth_m",
                requested=requested_depth,
                used=used_depth,
                reason=requested_failure or REASON_NO_ROCKER_HEADING,
            )
        )
    if used_radius != requested_radius:
        notices.append(
            BowHandleNotice(
                parameter="forefoot_radius_m",
                requested=requested_radius,
                used=used_radius,
                reason="the solver replaced the requested radius",
            )
        )
    if used_rake != requested_rake:
        notices.append(
            BowHandleNotice(
                parameter="stem_rake_deg",
                requested=requested_rake,
                used=used_rake,
                reason="the solver replaced the requested rake",
            )
        )
    return tuple(notices)


_EMITTED_WARNINGS: set[HullParameters] = set()


def bow_profile(params: HullParameters) -> BowProfile:
    """Build the bow profile and warn if a designer handle was changed."""
    profile = _solve_bow_profile(params)
    if profile.warnings and params not in _EMITTED_WARNINGS:
        _EMITTED_WARNINGS.add(params)
        for notice in profile.warnings:
            warnings.warn(BowHandleWarning(notice), stacklevel=2)
    return profile


def bow_profile_warnings(params: HullParameters) -> tuple[BowHandleNotice, ...]:
    """Return bow-handle warnings without requiring the caller to catch them."""
    if not params.experimental_forefoot:
        return ()
    return _solve_bow_profile(params).warnings


def profile_slope(params: HullParameters, x: float) -> float | None:
    """dz/dx of the reshaped bow profile, or None aft of the local rocker."""
    bow = bow_profile(params)
    x = float(x)
    if x < bow.x_local - 1e-12:
        return None
    step = 1e-4
    z0 = profile_z(params, x - step)
    z1 = profile_z(params, x + step)
    if z0 is None:
        z0 = profile_z(params, x)
    if z1 is None:
        z1 = profile_z(params, min(x + step, bow.x_head))
    return float((z1 - z0) / (2.0 * step))


def profile_z(params: HullParameters, x: float) -> float | None:
    """Return the reshaped bow profile, or None aft of the local rocker."""
    bow = bow_profile(params)
    x = float(x)
    if x < bow.x_local - 1e-12:
        return None
    if x <= bow.x_start:
        z0, s0, c0 = _family_rocker(params, bow.x_local)
        slope_start = (bow.blend_z[1] - bow.blend_z[0]) / max(bow.blend_x[1] - bow.blend_x[0], 1e-12)
        return float(
            _quintic(x, bow.x_local, bow.x_start, z0, s0, c0, bow.z_start, slope_start, 0.0)
        )
    if x < bow.x_join - 1e-12:
        return float(np.interp(x, bow.blend_x, bow.blend_z))
    rake = math.radians(bow.rake_deg)
    return float((x - bow.x_fp) / max(math.tan(rake), 1e-9))


def built_loa_m(params: HullParameters) -> float:
    return float(bow_profile(params).loa_m)
