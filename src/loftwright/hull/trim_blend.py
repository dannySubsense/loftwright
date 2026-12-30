"""Plan-half-breadth cut for the opt-in trim-blend bow.

This is a local edit definition on the already-faired default hull. It does
not regenerate the loft, and it does not build the bow surface. The bow
surface is made in Rhino by ``LoftwrightTrimBlendBow``.

The cut is one plan half-breadth ``h(z)``. The lower end of the cut is
placed at ``x = stem x - wedge_start_aft_of_fp_m`` at the taper height, so
the wedge start sets where the cut begins. ``h(z)`` starts at the surface
half-breadth of that point, rises by a smootherstep to the peak opening,
and closes only above the peak. Each cut point is the surface point where
``z`` equals the sample height and ``y`` equals ``h(z)``, solved on the
NURBS surface. Girth from the stem is the surface distance from the stem
to that point, and it is reported only.

A dip is the drop below the running maximum half-breadth from the forefoot
to the peak. Closing above the peak is required. A rise after that closing
has started is not.

Handle defaults are construction choices, not precedent measurements.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import rhino3dm as rhino

from loftwright.domain.hull import HullParameters
from loftwright.hull.nurbs import evaluate_surface, interpolate_curve
from loftwright.hull.parametric import keel_z, sheer_z

BOW_METHOD_LOFT = "loft"
BOW_METHOD_TRIM_BLEND = "trim_blend"
BOW_METHODS = (BOW_METHOD_LOFT, BOW_METHOD_TRIM_BLEND)

DEFAULT_WEDGE_START_AFT_OF_FP_M = 0.45
WEDGE_START_AFT_OF_FP_RANGE_M = (0.25, 0.50)
DEFAULT_WEDGE_OFFSET_SHEER_M = 0.008
WEDGE_OFFSET_SHEER_RANGE_M = (0.008, 0.020)
DEFAULT_PROFILE_OFFSET_M = 0.012
PROFILE_OFFSET_RANGE_M = (0.012, 0.030)
DEFAULT_PROFILE_TAPER_END_Z_M = -0.15
PROFILE_TAPER_END_Z_RANGE_M = (-0.16, 0.40)

WEDGE_START_NOTE = (
    "Default 0.45 m: plan distance aft of the stem, at the taper height, "
    "where the cut starts. This is a default, not a precedent-backed value."
)
WEDGE_OFFSET_SHEER_NOTE = (
    "Default 0.008 m: added to the profile offset to make the peak plan "
    "opening. This is a default, not a precedent-backed value."
)
PROFILE_OFFSET_NOTE = (
    "Default 0.012 m: added to the sheer offset to make the peak plan "
    "opening 0.020 m above the half-breadth at the wedge start. The cut is "
    "defined by that half-breadth. This is a default, not a precedent-backed value."
)
PROFILE_TAPER_END_NOTE = (
    "Default z = -0.15 m: the plan opening reaches zero near the forefoot "
    "turn into the keel, and this height is above the keel at the default "
    "wedge start. If a requested height is below the keel at the wedge "
    "start, the cut starts at that keel height and records the requested "
    "and used values. This is a default, not a precedent-backed value."
)

CUT_SAMPLES = 81
RISE_SAMPLES = 73
CLOSE_SAMPLES = 9
PLAN_TOL_M = 1.0e-6
SURFACE_TOL_M = 1.0e-6
# Plan peak sits below the sheer so the closing samples stay on waterlines
# that still exist. At the sheer height the constant-z waterline is the stem head.
PEAK_BELOW_SHEER_M = 0.14


@dataclass(frozen=True)
class TrimBlendNotice:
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
            f"{self.parameter} requested {self.requested} but trim_blend "
            f"used {self.used}: {self.reason}"
        )


@dataclass(frozen=True)
class TrimBlendHandles:
    wedge_start_aft_of_fp_m: float
    wedge_offset_sheer_m: float
    profile_offset_m: float
    profile_taper_end_z_m: float
    wedge_start_x_m: float
    peak_opening_m: float
    notes: tuple[str, ...]


@dataclass(frozen=True)
class CutPlanReport:
    setback_monotone: bool
    peak_z_m: float
    forefoot_local_minima: int
    closing_rises: int
    closing_reversal_required: bool
    max_forefoot_drop_m: float
    max_closing_rise_m: float
    max_surface_distance_m: float


@dataclass(frozen=True)
class TrimBlendResult:
    handles: TrimBlendHandles
    notices: tuple[TrimBlendNotice, ...]
    cut_port: np.ndarray
    cut_starboard: np.ndarray
    stem_curve: np.ndarray
    cut_nurbs_port: rhino.NurbsCurve
    cut_nurbs_starboard: rhino.NurbsCurve
    stem_nurbs: rhino.NurbsCurve
    plan: CutPlanReport
    loa_m: float
    girth_z_m: np.ndarray
    girth_from_stem_m: np.ndarray


def resolve_handles(params: HullParameters) -> TrimBlendHandles:
    peak_opening = float(params.profile_offset_m) + float(params.wedge_offset_sheer_m)
    return TrimBlendHandles(
        wedge_start_aft_of_fp_m=float(params.wedge_start_aft_of_fp_m),
        wedge_offset_sheer_m=float(params.wedge_offset_sheer_m),
        profile_offset_m=float(params.profile_offset_m),
        profile_taper_end_z_m=float(params.profile_taper_end_z_m),
        wedge_start_x_m=float("nan"),
        peak_opening_m=peak_opening,
        notes=(
            WEDGE_START_NOTE,
            WEDGE_OFFSET_SHEER_NOTE,
            PROFILE_OFFSET_NOTE,
            PROFILE_TAPER_END_NOTE,
        ),
    )


def _smootherstep(t: float) -> float:
    x = min(1.0, max(0.0, float(t)))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def _as_xyz(point: rhino.Point3d) -> np.ndarray:
    return np.array([float(point.X), float(point.Y), float(point.Z)], dtype=np.float64)


def _as_vec(vector: rhino.Vector3d) -> np.ndarray:
    return np.array([float(vector.X), float(vector.Y), float(vector.Z)], dtype=np.float64)


class _PortSurface:
    """NURBS evaluator and surface solves for the original port hull."""

    def __init__(self, surface: rhino.NurbsSurface) -> None:
        self.surface = surface
        self._u_domain = surface.Domain(0)
        self._v_domain = surface.Domain(1)

    def evaluate(self, u: float, v: float, n: int = 0) -> tuple[np.ndarray, list[np.ndarray]]:
        uu = self._u_domain.ParameterAt(float(np.clip(u, 0.0, 1.0)))
        vv = self._v_domain.ParameterAt(float(np.clip(v, 0.0, 1.0)))
        ok, point, ders = self.surface.Evaluate(uu, vv, n)
        if not ok:
            raise RuntimeError(f"port surface evaluate failed at ({u}, {v})")
        derivatives = [_as_vec(item) for item in ders] if n > 0 else []
        return _as_xyz(point), derivatives

    def stem_at_z(self, z: float) -> tuple[np.ndarray, float]:
        """Surface point on the stem edge at this height."""
        z = float(z)
        lo, hi = 0.70, 1.0
        z_lo = float(self.evaluate(lo, 0.0, 0)[0][2])
        z_hi = float(self.evaluate(hi, 0.0, 0)[0][2])
        if z <= z_lo:
            point, _ = self.evaluate(lo, 0.0, 0)
            return point, lo
        if z >= z_hi:
            point, _ = self.evaluate(hi, 0.0, 0)
            return point, hi
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            point, ders = self.evaluate(mid, 0.0, 1)
            err = float(point[2]) - z
            if abs(err) <= 1e-12:
                return point, mid
            slope = float(ders[0][2])
            nxt = mid - err / slope if abs(slope) > 1e-12 else 0.5 * (lo + hi)
            if not (lo < nxt < hi):
                nxt = 0.5 * (lo + hi)
            if err > 0.0:
                hi = mid
            else:
                lo = mid
            if abs(hi - lo) < 1e-14:
                break
        u = 0.5 * (lo + hi)
        point, _ = self.evaluate(u, 0.0, 0)
        return point, u

    def _v_at_uz(self, u: float, z: float, v_guess: float) -> tuple[np.ndarray, float]:
        """Solve v so the surface point at this u has the requested height."""
        u = float(np.clip(u, 0.0, 1.0))
        z = float(z)
        v = float(np.clip(v_guess, 0.0, 1.0))
        for _ in range(20):
            point, ders = self.evaluate(u, v, 1)
            err = float(point[2]) - z
            if abs(err) <= 1e-12:
                return point, v
            slope = float(ders[1][2])
            if abs(slope) < 1e-12:
                break
            nxt = v - err / slope
            if nxt < 0.0 or nxt > 1.0:
                break
            v = nxt
        lo, hi = 0.0, 1.0
        z_lo = float(self.evaluate(u, lo, 0)[0][2])
        z_hi = float(self.evaluate(u, hi, 0)[0][2])
        if abs(z_lo - z) <= 1e-9:
            point, _ = self.evaluate(u, lo, 0)
            return point, lo
        if abs(z_hi - z) <= 1e-9:
            point, _ = self.evaluate(u, hi, 0)
            return point, hi
        if (z_lo - z) * (z_hi - z) > 0.0:
            raise RuntimeError(f"surface station u={u:.5f} does not reach z={z:.5f}")
        for _ in range(70):
            mid = 0.5 * (lo + hi)
            point, _ = self.evaluate(u, mid, 0)
            err = float(point[2]) - z
            if abs(err) <= 1e-12 or (hi - lo) < 1e-14:
                return point, mid
            if (z_lo - z) * err <= 0.0:
                hi = mid
            else:
                lo = mid
                z_lo = float(point[2])
        point, _ = self.evaluate(u, 0.5 * (lo + hi), 0)
        return point, 0.5 * (lo + hi)

    def point_at_half_breadth(self, z: float, half_breadth: float) -> tuple[np.ndarray, float, float]:
        """Surface point at this height and half-breadth, nearest the stem."""
        z = float(z)
        target = float(half_breadth)
        stem, u_stem = self.stem_at_z(z)
        if target <= float(stem[1]) + 1e-12:
            return stem, u_stem, 0.0
        u_hi = u_stem
        u_lo = u_stem
        y_lo = float(stem[1])
        reached = False
        for u_try in np.linspace(u_stem, 0.55, 46):
            try:
                y_try = float(self._v_at_uz(float(u_try), z, 0.4)[0][1])
            except RuntimeError:
                break
            u_lo = float(u_try)
            y_lo = y_try
            if y_lo + 1e-12 >= target:
                reached = True
                break
        if not reached:
            raise RuntimeError(
                f"waterline at z={z:.4f} cannot reach plan half-breadth {target:.6f} m"
            )
        u = 0.5 * (u_lo + u_hi)
        v_guess = 0.4
        for _ in range(30):
            point, v_guess = self._v_at_uz(u, z, v_guess)
            err = float(point[1]) - target
            if abs(err) <= 1e-12:
                break
            _, ders = self.evaluate(u, v_guess, 1)
            # dy/du along the waterline: Su_y - Sv_y * Sz_u / Sz_v
            sz_v = float(ders[1][2])
            if abs(sz_v) < 1e-12:
                slope = float(ders[0][1])
            else:
                slope = float(ders[0][1]) - float(ders[1][1]) * float(ders[0][2]) / sz_v
            nxt = u - err / slope if abs(slope) > 1e-12 else 0.5 * (u_lo + u_hi)
            if err > 0.0:
                u_lo = u
            else:
                u_hi = u
            if not (u_lo < nxt < u_hi):
                nxt = 0.5 * (u_lo + u_hi)
            u = nxt
        else:
            point, v_guess = self._v_at_uz(u, z, v_guess)
        if abs(float(point[1]) - target) > 1e-8 or abs(float(point[2]) - z) > 1e-8:
            raise RuntimeError(
                f"surface solve missed y={target:.6f}, z={z:.6f}: "
                f"got y={float(point[1]):.6f}, z={float(point[2]):.6f}"
            )
        return point, u, v_guess

    def point_at_xz(self, x: float, z: float) -> tuple[np.ndarray, float, float]:
        """Surface point at this station and height."""
        x = float(x)
        z = float(z)
        stem, u_stem = self.stem_at_z(z)
        if x >= float(stem[0]) - 1e-9:
            return stem, u_stem, 0.0
        u_hi = u_stem
        u_lo = u_stem
        x_lo = float(stem[0])
        reached = False
        for u_try in np.linspace(u_stem, 0.55, 46):
            try:
                x_try = float(self._v_at_uz(float(u_try), z, 0.4)[0][0])
            except RuntimeError:
                break
            u_lo = float(u_try)
            x_lo = x_try
            if x_lo <= x + 1e-12:
                reached = True
                break
        if not reached:
            raise RuntimeError(f"waterline at z={z:.4f} does not reach x={x:.4f}")
        u = 0.5 * (u_lo + u_hi)
        v_guess = 0.4
        point = stem
        for _ in range(30):
            point, v_guess = self._v_at_uz(u, z, v_guess)
            err = float(point[0]) - x
            if abs(err) <= 1e-12:
                break
            _, ders = self.evaluate(u, v_guess, 1)
            sz_v = float(ders[1][2])
            if abs(sz_v) < 1e-12:
                slope = float(ders[0][0])
            else:
                slope = float(ders[0][0]) - float(ders[1][0]) * float(ders[0][2]) / sz_v
            nxt = u - err / slope if abs(slope) > 1e-12 else 0.5 * (u_lo + u_hi)
            if err > 0.0:
                u_hi = u
            else:
                u_lo = u
            if not (u_lo < nxt < u_hi):
                nxt = 0.5 * (u_lo + u_hi)
            u = nxt
        if abs(float(point[0]) - x) > 1e-8 or abs(float(point[2]) - z) > 1e-8:
            raise RuntimeError(
                f"surface solve missed x={x:.6f}, z={z:.6f}: "
                f"got x={float(point[0]):.6f}, z={float(point[2]):.6f}"
            )
        return point, u, v_guess

    def girth_from_stem(self, z: float, u_cut: float) -> float:
        """Surface distance from the stem to the cut, along the waterline."""
        stem, u_stem = self.stem_at_z(z)
        if u_cut >= u_stem - 1e-12:
            return 0.0
        samples = [stem]
        v_guess = 0.2
        for u in np.linspace(u_stem, float(u_cut), 25):
            point, v_guess = self._v_at_uz(float(u), float(z), v_guess)
            samples.append(point)
        points = np.vstack(samples)
        return float(np.sum(np.linalg.norm(np.diff(points, axis=0), axis=1)))

    def closest_distance(self, point: np.ndarray) -> float:
        """Distance from a point to the surface, by a coarse search and Newton."""
        target = np.asarray(point, dtype=np.float64)
        seeds: list[tuple[float, float, float]] = []
        for u in np.linspace(0.55, 1.0, 46):
            for v in np.linspace(0.0, 1.0, 31):
                sample, _ = self.evaluate(float(u), float(v), 0)
                seeds.append((float(np.linalg.norm(sample - target)), float(u), float(v)))
        for u in np.linspace(0.80, 1.0, 81):
            for v in (0.0, 1.0):
                sample, _ = self.evaluate(float(u), float(v), 0)
                seeds.append((float(np.linalg.norm(sample - target)), float(u), float(v)))
        seeds.sort(key=lambda item: item[0])
        best = seeds[0][0]
        for _, u0, v0 in seeds[:6]:
            u, v = u0, v0
            for _ in range(30):
                sample, ders = self.evaluate(u, v, 1)
                residual = sample - target
                dist = float(np.linalg.norm(residual))
                if dist < best:
                    best = dist
                su, sv = ders[0], ders[1]
                gram = np.array(
                    [[float(su @ su), float(su @ sv)], [float(sv @ su), float(sv @ sv)]],
                    dtype=np.float64,
                )
                rhs = -np.array([float(su @ residual), float(sv @ residual)], dtype=np.float64)
                try:
                    step = np.linalg.solve(gram, rhs)
                except np.linalg.LinAlgError:
                    break
                scale = 1.0
                improved = False
                for _ in range(8):
                    cand_u = float(np.clip(u + scale * step[0], 0.0, 1.0))
                    cand_v = float(np.clip(v + scale * step[1], 0.0, 1.0))
                    cand, _ = self.evaluate(cand_u, cand_v, 0)
                    cand_dist = float(np.linalg.norm(cand - target))
                    if cand_dist <= dist:
                        u, v = cand_u, cand_v
                        improved = True
                        if cand_dist < best:
                            best = cand_dist
                        break
                    scale *= 0.5
                if not improved or float(np.linalg.norm(step)) < 1e-14:
                    break
        return float(best)


def _stem_inverse(params: HullParameters) -> tuple[np.ndarray, np.ndarray]:
    xs = np.linspace(max(0.0, params.loa_m - 2.6), float(params.loa_m), 2601)
    zs = np.array([keel_z(params, float(x)) for x in xs], dtype=np.float64)
    return xs, zs


def _x_stem_at_z(z: float, xs: np.ndarray, zs: np.ndarray) -> float:
    return float(np.interp(float(z), zs, xs))


def plan_opening_at_z(
    peak_opening_m: float,
    z: float,
    z_bottom: float,
    z_peak: float,
    z_sheer: float,
) -> float:
    """Smootherstep opening: zero at the taper end, peak opening at the peak, closed at the sheer."""
    if z <= z_peak:
        span = max(z_peak - z_bottom, 1e-9)
        return float(peak_opening_m) * _smootherstep((z - z_bottom) / span)
    span = max(z_sheer - z_peak, 1e-9)
    return float(peak_opening_m) * (1.0 - _smootherstep((z - z_peak) / span))


def _sheer_cut_point(hull: _PortSurface, half_breadth: float) -> tuple[np.ndarray, float]:
    """Surface point on the sheer edge at this half-breadth."""
    target = float(half_breadth)
    head, _ = hull.evaluate(1.0, 1.0, 0)
    if target <= float(head[1]) + 1e-12:
        return head, 1.0
    u_hi = 1.0
    u_lo = 0.82
    y_lo = float(hull.evaluate(u_lo, 1.0, 0)[0][1])
    if y_lo + 1e-9 < target:
        raise RuntimeError(f"sheer edge cannot reach plan half-breadth {target:.6f} m")
    u = 0.5 * (u_lo + u_hi)
    point = head
    for _ in range(40):
        point, ders = hull.evaluate(u, 1.0, 1)
        err = float(point[1]) - target
        if abs(err) <= 1e-12:
            break
        slope = float(ders[0][1])
        nxt = u - err / slope if abs(slope) > 1e-12 else 0.5 * (u_lo + u_hi)
        if err > 0.0:
            u_lo = u
        else:
            u_hi = u
        if not (u_lo < nxt < u_hi):
            nxt = 0.5 * (u_lo + u_hi)
        u = nxt
    if abs(float(point[1]) - target) > 1e-8:
        raise RuntimeError(
            f"sheer solve missed half-breadth {target:.6f} m; reached {float(point[1]):.6f} m"
        )
    return point, u


def measure_cut_plan(cut: np.ndarray, girth_from_stem_m: np.ndarray) -> CutPlanReport:
    """Measure plan dips as the drop below the running maximum, forefoot to peak."""
    y = np.asarray(cut[:, 1], dtype=np.float64)
    z = np.asarray(cut[:, 2], dtype=np.float64)
    peak = int(np.argmax(y))
    running_max = float(y[0])
    max_drop = 0.0
    forefoot_minima = 0
    for i in range(0, peak + 1):
        running_max = max(running_max, float(y[i]))
        drop = running_max - float(y[i])
        if drop > max_drop:
            max_drop = drop
        if drop > PLAN_TOL_M:
            forefoot_minima += 1
    running_min = float(y[peak])
    max_rise = 0.0
    closing_rises = 0
    for i in range(peak + 1, len(y)):
        running_min = min(running_min, float(y[i]))
        rise = float(y[i]) - running_min
        if rise > max_rise:
            max_rise = rise
        if rise > PLAN_TOL_M:
            closing_rises += 1
    girth = np.asarray(girth_from_stem_m, dtype=np.float64)
    girth_monotone = bool(len(girth) < 2 or np.all(np.diff(girth) >= -1e-12))
    return CutPlanReport(
        setback_monotone=girth_monotone,
        peak_z_m=float(z[peak]),
        forefoot_local_minima=int(forefoot_minima),
        closing_rises=int(closing_rises),
        closing_reversal_required=bool(peak < len(y) - 1 and y[-1] < y[peak] - PLAN_TOL_M),
        max_forefoot_drop_m=float(max_drop),
        max_closing_rise_m=float(max_rise),
        max_surface_distance_m=0.0,
    )


def _nurbs_curve_from_points(points: np.ndarray) -> rhino.NurbsCurve:
    samples = np.asarray(points, dtype=np.float64)
    controls, knots = interpolate_curve(samples)
    packed = [
        rhino.Point3d(float(point[0]), float(point[1]), float(point[2]))
        for point in controls
    ]
    curve = rhino.NurbsCurve.Create(False, 3, packed)
    if curve is None:
        raise RuntimeError("rhino3dm failed to allocate a NurbsCurve")
    if curve.Knots.Count != len(knots) - 2:
        raise RuntimeError("unexpected NurbsCurve knot count")
    for i in range(curve.Knots.Count):
        curve.Knots[i] = float(knots[i + 1])
    if not curve.IsValid:
        raise RuntimeError(f"cut NURBS curve is invalid: {curve.IsValidWithLog()}")
    return curve


def _mirror_y(points: np.ndarray) -> np.ndarray:
    mirrored = np.array(points, dtype=np.float64, copy=True)
    mirrored[:, 1] *= -1.0
    return mirrored


def apply_trim_blend(params: HullParameters, port: rhino.NurbsSurface) -> TrimBlendResult:
    """Build the plan-half-breadth cut on the default port surface."""
    if params.experimental_forefoot:
        raise ValueError("trim_blend cannot be combined with experimental_forefoot")
    handles = resolve_handles(params)
    hull = _PortSurface(port)
    stem_xs, stem_zs = _stem_inverse(params)
    z_sheer = float(sheer_z(params, params.loa_m))
    requested_bottom = float(handles.profile_taper_end_z_m)
    z_bottom = requested_bottom
    notices: list[TrimBlendNotice] = []
    stem_bottom, _ = hull.stem_at_z(z_bottom)
    start_x = float(stem_bottom[0]) - float(handles.wedge_start_aft_of_fp_m)
    z_keel = float(keel_z(params, start_x))
    if z_bottom < z_keel:
        notices.append(
            TrimBlendNotice(
                parameter="profile_taper_end_z_m",
                requested=requested_bottom,
                used=z_keel,
                reason="clamped to keel z at the wedge start",
            )
        )
        z_bottom = z_keel
        stem_bottom, _ = hull.stem_at_z(z_bottom)
        start_x = float(stem_bottom[0]) - float(handles.wedge_start_aft_of_fp_m)
    handles = replace(handles, wedge_start_x_m=start_x)
    z_peak = z_sheer - PEAK_BELOW_SHEER_M
    if z_peak <= z_bottom + 1e-9:
        raise ValueError(
            f"profile taper end z={z_bottom:.4f} m leaves no rise to the plan peak "
            f"at z={z_peak:.4f} m"
        )

    start_point, _, _ = hull.point_at_xz(start_x, z_bottom)
    h_start = float(start_point[1])
    sheer_head, _ = hull.evaluate(1.0, 1.0, 0)
    h_sheer = float(sheer_head[1]) + float(handles.peak_opening_m)
    h_peak = h_start + float(handles.peak_opening_m)
    if h_sheer >= h_peak:
        raise RuntimeError("sheer half-breadth must stay below the plan peak")

    rise_z = np.linspace(z_bottom, z_peak, RISE_SAMPLES)
    close_z = np.linspace(z_peak, z_sheer, CLOSE_SAMPLES)[1:]
    dense_z = np.concatenate([rise_z, close_z])
    dense_cut = []
    dense_girth = []
    for index, z in enumerate(dense_z):
        if index == 0:
            hit = start_point
            half_breadth = h_start
            girth = hull.girth_from_stem(float(z), hull.point_at_xz(start_x, float(z))[1])
        else:
            if float(z) <= z_peak:
                span = max(z_peak - z_bottom, 1e-9)
                half_breadth = h_start + (h_peak - h_start) * _smootherstep((float(z) - z_bottom) / span)
            else:
                span = max(z_sheer - z_peak, 1e-9)
                half_breadth = h_peak + (h_sheer - h_peak) * _smootherstep((float(z) - z_peak) / span)
            if abs(float(z) - z_sheer) <= 1e-12:
                hit, u_cut = _sheer_cut_point(hull, half_breadth)
                girth = 0.0
                samples = [hull.evaluate(1.0, 1.0, 0)[0]]
                for u in np.linspace(1.0, u_cut, 17):
                    samples.append(hull.evaluate(float(u), 1.0, 0)[0])
                girth = float(np.sum(np.linalg.norm(np.diff(np.vstack(samples), axis=0), axis=1)))
            else:
                hit, u_cut, _ = hull.point_at_half_breadth(float(z), half_breadth)
                girth = hull.girth_from_stem(float(z), u_cut)
        if abs(float(hit[1]) - half_breadth) > 1e-6:
            raise RuntimeError(
                f"surface at z={float(z):.4f} cannot reach plan half-breadth "
                f"{half_breadth:.6f} m; reached {float(hit[1]):.6f} m"
            )
        dense_cut.append([float(hit[0]), max(float(hit[1]), 0.0), float(hit[2])])
        dense_girth.append(girth)
    cut_port = np.asarray(dense_cut, dtype=np.float64)
    girth_from_stem = np.asarray(dense_girth, dtype=np.float64)

    stem_z = np.linspace(z_bottom, z_sheer, CUT_SAMPLES)
    stem_curve = np.array(
        [
            [
                float(params.loa_m) if abs(float(z) - z_sheer) <= 1e-12 else _x_stem_at_z(float(z), stem_xs, stem_zs),
                0.0,
                float(z),
            ]
            for z in stem_z
        ],
        dtype=np.float64,
    )
    stem_curve[-1, 0] = float(params.loa_m)
    stem_curve[-1, 2] = z_sheer
    plan = measure_cut_plan(cut_port, girth_from_stem)
    surface_distance = max(hull.closest_distance(point) for point in cut_port)
    plan = replace(plan, max_surface_distance_m=float(surface_distance))
    if surface_distance > SURFACE_TOL_M:
        raise RuntimeError(
            f"trim-blend cut leaves the hull surface by {surface_distance:.6e} m"
        )
    if plan.max_forefoot_drop_m > PLAN_TOL_M or plan.max_closing_rise_m > PLAN_TOL_M:
        raise RuntimeError(
            "trim-blend cut plan is not monotone: "
            f"forefoot drop {plan.max_forefoot_drop_m:.6f} m, "
            f"closing rise {plan.max_closing_rise_m:.6f} m"
        )
    if not plan.closing_reversal_required:
        raise RuntimeError("trim-blend cut plan does not close above the peak")
    return TrimBlendResult(
        handles=handles,
        notices=tuple(notices),
        cut_port=cut_port,
        cut_starboard=_mirror_y(cut_port),
        stem_curve=stem_curve,
        cut_nurbs_port=_nurbs_curve_from_points(cut_port),
        cut_nurbs_starboard=_nurbs_curve_from_points(_mirror_y(cut_port)),
        stem_nurbs=_nurbs_curve_from_points(stem_curve),
        plan=plan,
        loa_m=float(params.loa_m),
        girth_z_m=dense_z,
        girth_from_stem_m=girth_from_stem,
    )


def sample_untrimmed_point(surface: rhino.NurbsSurface, u: float, v: float) -> np.ndarray:
    """Evaluate the original hull. Used by the outside-the-cut identity gate."""
    return evaluate_surface(surface, float(u), float(v))


def trim_blend_export_payload(result: TrimBlendResult) -> dict[str, object]:
    """Cut samples and ribbon inputs for the headless contract test."""
    return {
        "loa_m": float(result.loa_m),
        "peak_opening_m": float(result.handles.peak_opening_m),
        "girth_z_m": [float(item) for item in result.girth_z_m],
        "girth_from_stem_m": [float(item) for item in result.girth_from_stem_m],
        "max_cut_surface_distance_m": float(result.plan.max_surface_distance_m),
        "wedge_start_x_m": float(result.handles.wedge_start_x_m),
        "cut_port": result.cut_port.tolist(),
        "stem_curve": result.stem_curve.tolist(),
        "stem_head": [float(result.stem_curve[-1, 0]), 0.0, float(result.stem_curve[-1, 2])],
        "peak_z_m": float(result.plan.peak_z_m),
        "forefoot_local_minima": int(result.plan.forefoot_local_minima),
        "max_forefoot_drop_m": float(result.plan.max_forefoot_drop_m),
        "max_closing_rise_m": float(result.plan.max_closing_rise_m),
        "closing_rises": int(result.plan.closing_rises),
        "ribbon_width_m": 0.020,
    }


def write_trim_blend_layers(path, surfaces: dict, result: TrimBlendResult) -> None:
    """Add cut and reference layers. rhino3dm cannot split the hull."""
    from pathlib import Path

    from loftwright.hull.generator import (
        _ensure_layer,
        _stable_uuid,
        canonicalize_3dm_bytes,
    )

    path = Path(path)
    model = rhino.File3dm.Read(str(path))
    if model is None:
        raise RuntimeError(f"rhino3dm failed to reload {path}")

    def add_surface(surface, name: str, layer: str, *, locked: bool = False) -> None:
        attrs = rhino.ObjectAttributes()
        attrs.Name = name
        attrs.ObjectId = _stable_uuid(f"object/{name}")
        attrs.LayerIndex = _ensure_layer(model, layer)
        if locked:
            attrs.Mode = rhino.ObjectMode.Locked
        model.Objects.AddSurface(surface, attrs)

    def add_curve(curve, name: str, layer: str) -> None:
        attrs = rhino.ObjectAttributes()
        attrs.Name = name
        attrs.ObjectId = _stable_uuid(f"object/{name}")
        attrs.LayerIndex = _ensure_layer(model, layer)
        model.Objects.AddCurve(curve, attrs)

    # rhino3dm cannot trim. These are the hull surfaces the Rhino command splits.
    add_surface(surfaces["port"], "Port hull for trim", "bow::trimmed_hull")
    add_surface(surfaces["starboard"], "Starboard hull for trim", "bow::trimmed_hull")
    add_curve(result.cut_nurbs_port, "Port cut curve", "bow::cut")
    add_curve(result.cut_nurbs_starboard, "Starboard cut curve", "bow::cut")
    add_curve(result.stem_nurbs, "Stem centreline", "bow::cut")
    add_surface(surfaces["port"], "Reference port hull", "bow::reference_hull", locked=True)
    add_surface(surfaces["starboard"], "Reference starboard hull", "bow::reference_hull", locked=True)
    for index in range(model.Layers.Count):
        if model.Layers[index].Name == "bow::reference_hull":
            model.Layers[index].IsLocked = True
    if not model.Write(str(path), 8):
        raise RuntimeError(f"failed to write {path}")
    path.write_bytes(canonicalize_3dm_bytes(path.read_bytes()))
