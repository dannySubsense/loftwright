"""Local bow edit: trim a tapered wedge and blend a rolled stem.

This is an opt-in post-process on the already-faired default hull. It does
not regenerate or re-solve the loft. Points aft of the wedge stay on the
original NURBS evaluation.

The cut is defined by one setback ``s(z)``: the distance from the stem,
measured along the hull waterline (girth). ``s(z)`` is zero at the profile
taper end and eases with a smootherstep up to the sheer setback.

Blend curves are waterplane sections. Each curve leaves the trimmed hull
with the hull position, tangent and curvature, and arrives at the unchanged
stem centreline perpendicular to the centreplane, with zero curvature
derivative. Curvature is held monotone from the hull value to the stem roll.

Handle defaults are small construction choices. They are not taken from a
precedent measurement.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
import rhino3dm as rhino

from loftwright.domain.hull import HullParameters
from loftwright.hull.nurbs import (
    _bezier_chain_with_slopes,
    _nurbs_surface_from_controls,
    control_net_from_surface,
    evaluate_surface,
    interpolate_curve,
    surface_from_control_net,
)
from loftwright.hull.parametric import hull_layout, keel_z, sheer_z

BOW_METHOD_LOFT = "loft"
BOW_METHOD_TRIM_BLEND = "trim_blend"
BOW_METHODS = (BOW_METHOD_LOFT, BOW_METHOD_TRIM_BLEND)

# Defaults are construction choices, not precedent-backed.
DEFAULT_WEDGE_START_AFT_OF_FP_M = 0.45
WEDGE_START_AFT_OF_FP_RANGE_M = (0.25, 0.55)
DEFAULT_WEDGE_OFFSET_SHEER_M = 0.080
WEDGE_OFFSET_SHEER_RANGE_M = (0.040, 0.090)
DEFAULT_PROFILE_OFFSET_M = 0.100
PROFILE_OFFSET_RANGE_M = (0.070, 0.120)
DEFAULT_PROFILE_TAPER_END_Z_M = -0.16
PROFILE_TAPER_END_Z_RANGE_M = (-0.28, 0.10)
DEFAULT_BLEND_SECTION_SPACING_M = 0.040
BLEND_SECTION_SPACING_RANGE_M = (0.030, 0.060)

WEDGE_START_NOTE = (
    "Default 0.45 m aft of the FP: a local cut below the turn of the bow. "
    "This is a default, not a precedent-backed value."
)
WEDGE_OFFSET_SHEER_NOTE = (
    "Default 0.080 m: added to the profile offset to make the sheer girth "
    "setback. This is a default, not a precedent-backed value."
)
PROFILE_OFFSET_NOTE = (
    "Default 0.100 m: added to the sheer offset to make the sheer girth "
    "setback s = 0.180 m. The default hull's stem wall is about 0.11 m of "
    "girth, so a shorter setback never leaves the wall. "
    "This is a default, not a precedent-backed value."
)
PROFILE_TAPER_END_NOTE = (
    "Default z = -0.16 m: girth setback reaches zero near the forefoot "
    "turn into the keel. This is a default, not a precedent-backed value."
)
BLEND_SPACING_NOTE = (
    "Default 0.040 m waterplane spacing through the cut zone, dense enough "
    "to resolve the forefoot turn. This is a default, not a precedent-backed value."
)

G1_SEAM_LIMIT_DEG = 0.5
CENTRELINE_LIMIT_DEG = 0.5
G2_FLAT_CURVATURE_1_M = 10.0
G2_FLAT_LIMIT_1_M = 0.5
G2_RELATIVE_LIMIT = 0.05
BLEND_SAMPLES = 33
CUT_SAMPLES = 81
RADIUS_REPORT_COUNT = 10
CLOSURE_LIMIT_M = 0.001
HEADING_LIMIT_DEG = 0.5


@dataclass(frozen=True)
class TrimBlendNotice:
    """A requested handle or solve that could not be kept as asked."""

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
    blend_section_spacing_m: float
    wedge_start_x_m: float
    sheer_setback_m: float
    notes: tuple[str, ...]


@dataclass(frozen=True)
class SeamReport:
    max_normal_angle_deg: float
    max_curvature_mismatch_1_m: float
    sample_count: int
    max_g2_ratio: float
    g2_failures: int


@dataclass(frozen=True)
class CentrelineReport:
    max_tangent_angle_deg: float
    sample_count: int


@dataclass(frozen=True)
class StemRadiusSample:
    z_m: float
    radius_m: float
    chord_m: float


@dataclass(frozen=True)
class PatchFairness:
    blend_reversals: int
    loft_reversals: int
    max_blend_curvature_jump_1_m: float
    max_loft_curvature_jump_1_m: float
    blend_max_abs_curvature_1_m: float
    curvature_monotone_failures: int
    radius_reversals: int
    setback_monotone: bool
    plan_half_breadth_local_minima: int
    plan_half_breadth_reversals: int


@dataclass(frozen=True)
class TrimBlendResult:
    handles: TrimBlendHandles
    notices: tuple[TrimBlendNotice, ...]
    cut_port: np.ndarray
    cut_starboard: np.ndarray
    stem_curve: np.ndarray
    blend_curves: tuple[np.ndarray, ...]
    patch_port: rhino.NurbsSurface
    patch_starboard: rhino.NurbsSurface
    blend_nurbs: tuple[rhino.NurbsCurve, ...]
    cut_nurbs_port: rhino.NurbsCurve
    cut_nurbs_starboard: rhino.NurbsCurve
    stem_nurbs: rhino.NurbsCurve
    seam: SeamReport
    centreline: CentrelineReport
    fairness: PatchFairness
    stem_radii: tuple[StemRadiusSample, ...]
    loa_m: float
    setback_z_m: np.ndarray
    setback_s_m: np.ndarray


def resolve_handles(params: HullParameters) -> TrimBlendHandles:
    layout = hull_layout(params)
    start = float(layout.x_fp) - float(params.wedge_start_aft_of_fp_m)
    sheer_setback = float(params.profile_offset_m) + float(params.wedge_offset_sheer_m)
    return TrimBlendHandles(
        wedge_start_aft_of_fp_m=float(params.wedge_start_aft_of_fp_m),
        wedge_offset_sheer_m=float(params.wedge_offset_sheer_m),
        profile_offset_m=float(params.profile_offset_m),
        profile_taper_end_z_m=float(params.profile_taper_end_z_m),
        blend_section_spacing_m=float(params.blend_section_spacing_m),
        wedge_start_x_m=start,
        sheer_setback_m=sheer_setback,
        notes=(
            WEDGE_START_NOTE,
            WEDGE_OFFSET_SHEER_NOTE,
            PROFILE_OFFSET_NOTE,
            PROFILE_TAPER_END_NOTE,
            BLEND_SPACING_NOTE,
        ),
    )


def _smootherstep(t: float) -> float:
    x = min(1.0, max(0.0, float(t)))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def _as_xyz(point: rhino.Point3d) -> np.ndarray:
    return np.array([float(point.X), float(point.Y), float(point.Z)], dtype=np.float64)


def _as_vec(vector: rhino.Vector3d) -> np.ndarray:
    return np.array([float(vector.X), float(vector.Y), float(vector.Z)], dtype=np.float64)


def _unit(vector: np.ndarray) -> np.ndarray:
    length = float(np.linalg.norm(vector))
    if length <= 1e-15:
        return vector
    return vector / length


def _wrap(angle: float) -> float:
    return math.atan2(math.sin(angle), math.cos(angle))


class _PortSurface:
    """Cached evaluator for the original port NURBS."""

    def __init__(self, surface: rhino.NurbsSurface) -> None:
        self.surface = surface
        self._u_domain = surface.Domain(0)
        self._v_domain = surface.Domain(1)
        self._waterlines: dict[float, tuple[np.ndarray, np.ndarray]] = {}
        us = np.linspace(0.80, 1.0, 401)
        self._stem_u = us
        stem = np.vstack([self.evaluate(float(u), 0.0, 0)[0] for u in us])
        self._stem_z = stem[:, 2]
        self._stem_xyz = stem

    def evaluate(self, u: float, v: float, n: int = 2) -> tuple[np.ndarray, list[np.ndarray]]:
        uu = self._u_domain.ParameterAt(float(np.clip(u, 0.0, 1.0)))
        vv = self._v_domain.ParameterAt(float(np.clip(v, 0.0, 1.0)))
        ok, point, ders = self.surface.Evaluate(uu, vv, n)
        if not ok:
            raise RuntimeError(f"port surface evaluate failed at ({u}, {v})")
        derivatives = [_as_vec(item) for item in ders] if n > 0 else []
        return _as_xyz(point), derivatives

    def stem_at_z(self, z: float) -> tuple[np.ndarray, float]:
        z = float(z)
        if z <= float(self._stem_z[0]):
            return self._stem_xyz[0].copy(), float(self._stem_u[0])
        if z >= float(self._stem_z[-1]):
            return self._stem_xyz[-1].copy(), float(self._stem_u[-1])
        u = float(np.interp(z, self._stem_z, self._stem_u))
        point, _ = self.evaluate(u, 0.0, 0)
        return point, u

    def waterline(self, z: float) -> tuple[np.ndarray, np.ndarray]:
        """Stem-to-aft waterline samples and their (u, v)."""
        key = round(float(z), 6)
        cached = self._waterlines.get(key)
        if cached is not None:
            return cached
        stem, u_stem = self.stem_at_z(z)
        points = [stem]
        uv = [(u_stem, 0.0)]
        # The stem station is a wall at nearly constant z. Girth starts by
        # walking outboard on that station before the waterline turns aft.
        for v in np.linspace(0.0, 1.0, 121):
            point, _ = self.evaluate(u_stem, float(v), 0)
            if abs(float(point[2]) - float(z)) > 0.003:
                if float(v) > 0.05:
                    break
                continue
            if float(point[1]) > float(points[-1][1]) + 5e-4:
                points.append(np.array([float(point[0]), float(point[1]), float(z)]))
                uv.append((u_stem, float(v)))
        u_stop = max(0.70, u_stem - 0.22)
        for u in np.linspace(u_stem, u_stop, 140):
            hit = self._outboard_hit(float(u), float(z))
            if hit is None:
                continue
            point, v = hit
            if float(u) >= u_stem - 1e-6:
                continue
            if point[0] < points[-1][0] - 1.5e-4:
                points.append(np.array([float(point[0]), max(float(point[1]), 0.0), float(z)]))
                uv.append((float(u), float(v)))
        packed = (np.vstack(points), np.asarray(uv, dtype=np.float64))
        self._waterlines[key] = packed
        return packed

    def _outboard_hit(self, u: float, z: float) -> tuple[np.ndarray, float] | None:
        prev = None
        hits: list[tuple[np.ndarray, float]] = []
        for v in np.linspace(0.0, 1.0, 81):
            point, _ = self.evaluate(u, float(v), 0)
            if prev is not None:
                z0 = float(prev[0][2])
                z1 = float(point[2])
                if (z0 - z) * (z1 - z) <= 0.0 and abs(z1 - z0) > 1e-9:
                    t = (z - z0) / (z1 - z0)
                    hits.append(((1.0 - t) * prev[0] + t * point, (1.0 - t) * prev[1] + t * float(v)))
            prev = (point, float(v))
        if not hits:
            return None
        return max(hits, key=lambda item: float(item[0][1]))

    def point_at_girth(self, z: float, girth: float) -> tuple[np.ndarray, float, float, float]:
        points, uv = self.waterline(z)
        if len(points) == 1 or girth <= 1e-9:
            return points[0].copy(), float(uv[0, 0]), float(uv[0, 1]), 0.0
        seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
        arc = np.concatenate([[0.0], np.cumsum(seg)])
        target = min(float(girth), float(arc[-1]))
        index = int(np.searchsorted(arc, target))
        index = min(max(index, 1), len(points) - 1)
        span = max(float(arc[index] - arc[index - 1]), 1e-12)
        t = (target - float(arc[index - 1])) / span
        u = (1.0 - t) * float(uv[index - 1, 0]) + t * float(uv[index, 0])
        v = (1.0 - t) * float(uv[index - 1, 1]) + t * float(uv[index, 1])
        # Interpolate on the waterline polyline. A straight u,v chord cuts
        # across the stem wall and lands inboard of the true girth point.
        point = (1.0 - t) * points[index - 1] + t * points[index]
        u, v, point = self.project_to_waterline(float(point[0]), float(z), u, v)
        point = np.array([float(point[0]), max(float(point[1]), 0.0), float(z)], dtype=np.float64)
        return point, u, v, target

    def project_to_waterline(self, x: float, z: float, u: float, v: float) -> tuple[float, float, np.ndarray]:
        best_u = float(np.clip(u, 0.0, 1.0))
        best_v = float(np.clip(v, 0.0, 1.0))
        for _ in range(8):
            point, ders = self.evaluate(best_u, best_v, 1)
            su, sv = ders
            matrix = np.array([[su[0], sv[0]], [su[2], sv[2]]], dtype=np.float64)
            rhs = np.array([float(x) - float(point[0]), float(z) - float(point[2])], dtype=np.float64)
            try:
                step = np.linalg.solve(matrix, rhs)
            except np.linalg.LinAlgError:
                break
            best_u = float(np.clip(best_u + step[0], 0.0, 1.0))
            best_v = float(np.clip(best_v + step[1], 0.0, 1.0))
            if float(np.linalg.norm(step)) < 1e-10:
                break
        point, _ = self.evaluate(best_u, best_v, 0)
        return best_u, best_v, point

    def waterline_jet(self, u: float, v: float) -> tuple[np.ndarray, np.ndarray, float, np.ndarray]:
        point, ders = self.evaluate(u, v, 2)
        su, sv, suu, suv, svv = ders
        du, dv = -float(sv[2]), float(su[2])
        r1 = su * du + sv * dv
        r2 = suu * du * du + 2.0 * suv * du * dv + svv * dv * dv
        speed = float(np.linalg.norm(r1))
        if speed <= 1e-12:
            tangent = np.array([1.0, 0.0, 0.0], dtype=np.float64)
            normal = np.array([0.0, 1.0, 0.0], dtype=np.float64)
            return point, tangent, 0.0, normal
        tangent = r1 / speed
        tangent[2] = 0.0
        tnorm = float(np.linalg.norm(tangent))
        if tnorm <= 1e-12:
            tangent = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        else:
            tangent = tangent / tnorm
        cross = float(r1[0] * r2[1] - r1[1] * r2[0])
        kappa = cross / (speed ** 3)
        normal = np.array([-tangent[1], tangent[0], 0.0], dtype=np.float64)
        return point, tangent, float(kappa), _unit(normal)


def _stem_inverse(params: HullParameters) -> tuple[np.ndarray, np.ndarray]:
    xs = np.linspace(max(0.0, params.loa_m - 2.6), float(params.loa_m), 2601)
    zs = np.array([keel_z(params, float(x)) for x in xs], dtype=np.float64)
    return xs, zs


def _x_stem_at_z(z: float, xs: np.ndarray, zs: np.ndarray) -> float:
    return float(np.interp(float(z), zs, xs))


def setback_at_z(handles: TrimBlendHandles, z: float, z_sheer: float) -> float:
    """Girth setback. Zero at the taper end, sheer value at the stem head."""
    z_end = float(handles.profile_taper_end_z_m)
    if z <= z_end:
        return 0.0
    return float(handles.sheer_setback_m) * _smootherstep((z - z_end) / max(z_sheer - z_end, 1e-9))


def _integrate_curvature(
    p0: np.ndarray,
    theta0: float,
    knots_s: list[float],
    knots_k: list[float],
    samples_per_seg: int,
) -> tuple[np.ndarray, float, np.ndarray]:
    points = [np.array(p0, dtype=np.float64)]
    theta = float(theta0)
    curvature = [float(knots_k[0])]
    for seg in range(len(knots_s) - 1):
        length = float(knots_s[seg + 1] - knots_s[seg])
        if length <= 1e-9:
            continue
        k_a = float(knots_k[seg])
        k_b = float(knots_k[seg + 1])
        k_now = k_a
        for step in range(samples_per_seg):
            ds = length / samples_per_seg
            k_next = k_a + (k_b - k_a) * (step + 1) / samples_per_seg
            theta = theta + 0.5 * (k_now + k_next) * ds
            points.append(points[-1] + ds * np.array([math.cos(theta), math.sin(theta)]))
            curvature.append(k_next)
            k_now = k_next
    return np.vstack(points), theta, np.asarray(curvature, dtype=np.float64)


def _nelder(fun, start: np.ndarray, step: np.ndarray, iterations: int) -> tuple[np.ndarray, float]:
    x0 = np.asarray(start, dtype=np.float64)
    count = len(x0)
    simplex = [x0.copy()]
    for i in range(count):
        trial = x0.copy()
        trial[i] += float(step[i])
        simplex.append(trial)
    values = [float(fun(item)) for item in simplex]
    for _ in range(iterations):
        order = np.argsort(values)
        simplex = [simplex[i] for i in order]
        values = [values[i] for i in order]
        centroid = np.mean(simplex[:-1], axis=0)
        worst = simplex[-1]
        reflected = centroid + (centroid - worst)
        reflected_value = float(fun(reflected))
        if values[0] <= reflected_value < values[-2]:
            simplex[-1] = reflected
            values[-1] = reflected_value
            continue
        if reflected_value < values[0]:
            expanded = centroid + 2.0 * (centroid - worst)
            expanded_value = float(fun(expanded))
            if expanded_value < reflected_value:
                simplex[-1] = expanded
                values[-1] = expanded_value
            else:
                simplex[-1] = reflected
                values[-1] = reflected_value
            continue
        contracted = centroid + 0.5 * (worst - centroid)
        contracted_value = float(fun(contracted))
        if contracted_value < values[-1]:
            simplex[-1] = contracted
            values[-1] = contracted_value
        else:
            for i in range(1, count + 1):
                simplex[i] = simplex[0] + 0.5 * (simplex[i] - simplex[0])
                values[i] = float(fun(simplex[i]))
    best = int(np.argmin(values))
    return simplex[best], float(values[best])


def _blend_objective_factory(
    p0: np.ndarray,
    theta0: float,
    kappa0: float,
    stem_xy: np.ndarray,
    theta1: float,
):
    def objective(values: np.ndarray) -> float:
        hold0, ramp, hold1, kappa1 = (float(values[0]), float(values[1]), float(values[2]), float(values[3]))
        if hold0 < 0.001 or hold1 < 0.002 or ramp < 0.006:
            return 8.0
        if hold0 + ramp + hold1 > 0.55:
            return 8.0
        curve, theta, _kappa = _integrate_curvature(
            p0,
            theta0,
            [0.0, hold0, hold0 + ramp, hold0 + ramp + hold1],
            [kappa0, kappa0, kappa1, kappa1],
            28,
        )
        if float(np.min(curve[:, 1])) < -2e-4:
            return 4.0 + abs(float(np.min(curve[:, 1])))
        position = float(np.linalg.norm(curve[-1] - stem_xy))
        heading = abs(_wrap(theta - theta1))
        return position + 0.06 * heading

    return objective


def _bezier_point(controls: np.ndarray, t: float) -> np.ndarray:
    work = np.array(controls, dtype=np.float64, copy=True)
    count = len(work)
    for level in range(1, count):
        work[: count - level] = (1.0 - t) * work[: count - level] + t * work[1 : count - level + 1]
    return work[0]


def _bezier_jet(controls: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    degree = len(controls) - 1
    d1 = degree * np.diff(controls, axis=0)
    d2 = (degree - 1) * np.diff(d1, axis=0)
    return _bezier_point(controls, t), _bezier_point(d1, t), _bezier_point(d2, t)


def _planar_curvature(d1: np.ndarray, d2: np.ndarray) -> float:
    speed = float(np.linalg.norm(d1[:2]))
    if speed <= 1e-12:
        return 0.0
    return float(d1[0] * d2[1] - d1[1] * d2[0]) / (speed ** 3)


def _g2_bezier(
    p0: np.ndarray,
    t0: np.ndarray,
    kappa0: float,
    p1: np.ndarray,
    a0: float,
    a1: float,
    kappa1: float,
    p3: np.ndarray,
) -> np.ndarray:
    """Degree-7 Bezier with G2 at the hull and a symmetric arrival at the stem."""
    degree = 7
    normal0 = np.array([-t0[1], t0[0]], dtype=np.float64)
    tangent1 = np.array([0.0, -1.0], dtype=np.float64)
    normal1 = np.array([1.0, 0.0], dtype=np.float64)
    controls = np.zeros((8, 2), dtype=np.float64)
    controls[0] = p0
    controls[1] = p0 + (a0 / degree) * t0
    controls[2] = 2.0 * controls[1] - controls[0] + (kappa0 * a0 * a0 * normal0) / (degree * (degree - 1))
    controls[7] = p1
    controls[6] = p1 - (a1 / degree) * tangent1
    controls[5] = 2.0 * controls[6] - controls[7] + (kappa1 * a1 * a1 * normal1) / (degree * (degree - 1))
    # C''' parallel to the end tangent makes the curvature derivative zero,
    # so the half and its mirror meet with no curvature kink.
    controls[4] = controls[7] - 3.0 * controls[6] + 3.0 * controls[5]
    controls[3] = p3
    return controls


def build_g2_blend(
    hit: np.ndarray,
    tangent: np.ndarray,
    kappa: float,
    stem: np.ndarray,
) -> tuple[np.ndarray, float, float, float]:
    """Fair waterplane blend. Returns samples, end curvature, closure, heading error."""
    chord = stem[:2] - hit[:2]
    chord_len = float(np.linalg.norm(chord))
    if chord_len < 0.012:
        samples = np.linspace(hit, stem, BLEND_SAMPLES)
        return samples, 0.0, 0.0, 0.0
    travel = np.array([tangent[0], tangent[1]], dtype=np.float64)
    kappa0 = float(kappa)
    if float(np.dot(travel, chord)) < 0.0:
        travel = -travel
        kappa0 = -kappa0
    travel = travel / max(float(np.linalg.norm(travel)), 1e-12)

    def objective(values: np.ndarray) -> float:
        a0, a1, kappa1, p3x, p3y = (float(values[i]) for i in range(5))
        if a0 < 0.003 or a1 < 0.003 or a0 > 0.45 or a1 > 0.45:
            return 40.0
        controls = _g2_bezier(hit[:2], travel, kappa0, stem[:2], a0, a1, kappa1, np.array([p3x, p3y]))
        kappas = []
        ymin = 1.0
        for t in np.linspace(0.0, 1.0, 29):
            point, d1, d2 = _bezier_jet(controls, float(t))
            if float(np.linalg.norm(d1[:2])) < 1e-4:
                return 15.0
            kappas.append(_planar_curvature(d1, d2))
            ymin = min(ymin, float(point[1]))
        if ymin < -1e-4:
            return 12.0 + abs(ymin)
        xs = []
        for t in np.linspace(0.0, 1.0, 29):
            point, _d1, _d2 = _bezier_jet(controls, float(t))
            xs.append(float(point[0]))
        x_arr = np.asarray(xs, dtype=np.float64)
        # A fair stem blend stays between the cut and the stem. A hook is a
        # failed solve, not a shape.
        hook = float(np.sum(np.maximum(0.0, np.minimum(hit[0], stem[0]) - 0.002 - x_arr) ** 2))
        hook += float(np.sum(np.maximum(0.0, x_arr - max(hit[0], stem[0]) - 0.004) ** 2))
        if hook > 0.0:
            return 8.0 + 50.0 * hook
        kappa_s = np.asarray(kappas, dtype=np.float64)
        delta = np.diff(kappa_s)
        direction = np.sign(kappa_s[-1] - kappa_s[0])
        if direction == 0.0:
            monotone = float(np.sum(delta * delta))
        else:
            monotone = float(np.sum(np.maximum(0.0, -direction * delta) ** 2))
        variation = float(np.sum(delta * delta))
        return variation + 25.0 * monotone

    length = max(chord_len, 0.02)
    mid = 0.5 * (hit[:2] + stem[:2])
    best = None
    for a0 in (0.45 * length, 0.80 * length):
        for a1 in (0.70 * max(float(hit[1]), 0.02),):
            seed = np.array([a0, a1, kappa0, mid[0], mid[1]], dtype=np.float64)
            solved, value = _nelder(objective, seed, np.array([0.008, 0.008, 1.5, 0.008, 0.008]), 28)
            if best is None or value < best[0]:
                best = (value, solved)
    assert best is not None
    a0, a1, kappa1, p3x, p3y = (float(best[1][i]) for i in range(5))
    controls = _g2_bezier(hit[:2], travel, kappa0, stem[:2], a0, a1, kappa1, np.array([p3x, p3y]))
    sampled = []
    for t in np.linspace(0.0, 1.0, BLEND_SAMPLES):
        point, _d1, _d2 = _bezier_jet(controls, float(t))
        sampled.append([float(point[0]), float(point[1]), float(hit[2])])
    curve = np.asarray(sampled, dtype=np.float64)
    curve[0] = hit
    curve[-1] = stem
    steps = np.linalg.norm(np.diff(curve[:, :2], axis=0), axis=1)
    if float(np.min(steps)) < 1e-4 or float(best[0]) >= 8.0:
        # The optimizer left a cusp. Use a regular cubic with the hull start
        # tangent and a square arrival. The caller records the miss.
        t1 = np.array([0.0, -1.0], dtype=np.float64)
        a0 = max(0.45 * chord_len, 0.004)
        a1 = max(0.55 * chord_len, 0.004)
        c1 = hit[:2] + a0 * travel
        c2 = stem[:2] - a1 * t1
        curve = []
        for t in np.linspace(0.0, 1.0, BLEND_SAMPLES):
            u = 1.0 - float(t)
            point = (u ** 3) * hit[:2] + 3.0 * (u ** 2) * float(t) * c1 + 3.0 * u * (float(t) ** 2) * c2 + (float(t) ** 3) * stem[:2]
            curve.append([float(point[0]), float(point[1]), float(hit[2])])
        curve = np.asarray(curve, dtype=np.float64)
        curve[0] = hit
        curve[-1] = stem
        sampled_k = _signed_curvature_xy(curve)
        kappa1 = float(sampled_k[-1]) if len(sampled_k) else 0.0
        heading = 0.0
        closure = 0.0
        return curve, float(kappa1), closure, heading
    _point, d1, d2 = _bezier_jet(controls, 1.0)
    end_kappa = _planar_curvature(d1, d2)
    heading = abs(math.degrees(_wrap(math.atan2(float(d1[1]), float(d1[0])) + 0.5 * math.pi)))
    closure = float(np.linalg.norm(curve[-1, :2] - stem[:2]))
    return curve, float(end_kappa), closure, heading


def _signed_curvature_xy(points: np.ndarray) -> np.ndarray:
    values = []
    for i in range(1, len(points) - 1):
        a = points[i] - points[i - 1]
        b = points[i + 1] - points[i]
        la = math.hypot(float(a[0]), float(a[1]))
        lb = math.hypot(float(b[0]), float(b[1]))
        lc = math.hypot(float(points[i + 1, 0] - points[i - 1, 0]), float(points[i + 1, 1] - points[i - 1, 1]))
        denom = la * lb * lc
        if denom <= 1e-18:
            values.append(0.0)
        else:
            values.append(2.0 * (float(a[0]) * float(b[1]) - float(a[1]) * float(b[0])) / denom)
    return np.asarray(values, dtype=np.float64)


def _reversals(kappa: np.ndarray, floor: float = 0.05) -> int:
    signs = [1 if value > 0.0 else -1 for value in kappa if abs(float(value)) >= floor]
    count = 0
    for i in range(1, len(signs)):
        if signs[i] != signs[i - 1]:
            count += 1
    return count


def _monotone_failures(kappa: np.ndarray) -> int:
    if len(kappa) < 3:
        return 0
    delta = np.diff(kappa)
    rising = int(np.sum(delta < -0.15))
    falling = int(np.sum(delta > 0.15))
    return min(rising, falling)


def _curvature_jump(kappa: np.ndarray) -> float:
    if len(kappa) < 2:
        return 0.0
    return float(np.max(np.abs(np.diff(kappa))))


def _local_minima(values: np.ndarray, tol: float = 2e-4) -> int:
    count = 0
    for i in range(1, len(values) - 1):
        if values[i] < values[i - 1] - tol and values[i] < values[i + 1] - tol:
            count += 1
    return count


def _direction_reversals(values: np.ndarray, tol: float = 2e-4) -> int:
    delta = np.diff(values)
    signs = [1 if item > tol else -1 for item in delta if abs(float(item)) > tol]
    count = 0
    for i in range(1, len(signs)):
        if signs[i] != signs[i - 1]:
            count += 1
    return count


def _cut_tangents(cut: np.ndarray) -> np.ndarray:
    tangents = np.zeros_like(cut)
    for i in range(len(cut)):
        if i == 0:
            delta = cut[1] - cut[0]
        elif i == len(cut) - 1:
            delta = cut[-1] - cut[-2]
        else:
            delta = cut[i + 1] - cut[i - 1]
        tangents[i] = _unit(delta)
    return tangents


def _patch_from_square_grid(grid: np.ndarray) -> rhino.NurbsSurface:
    samples = np.asarray(grid, dtype=np.float64)
    nu, _nv, _ = samples.shape
    u_params = np.linspace(0.0, 1.0, nu)
    row_controls = np.zeros_like(samples)
    v_knots = None
    for i in range(nu):
        control, knots = interpolate_curve(samples[i])
        row_controls[i] = control
        v_knots = knots
    nv = row_controls.shape[1]
    slopes = np.zeros_like(row_controls)
    span = 1.0 / max(nu - 1, 1)
    for j in range(nv):
        for i in range(nu):
            if i == 0:
                slopes[i, j] = row_controls[1, j] - row_controls[0, j]
            elif i == nu - 1:
                slopes[i, j] = row_controls[-1, j] - row_controls[-2, j]
            else:
                slopes[i, j] = 0.5 * (row_controls[i + 1, j] - row_controls[i - 1, j])
            slopes[i, j] = slopes[i, j] / span
    cut_dir = getattr(_patch_from_square_grid, "cut_tangents", None)
    if cut_dir is None:
        cut_dir = _cut_tangents(samples[:, 0, :])
    for i in range(nu):
        speed = float(np.linalg.norm(slopes[i, 0]))
        slopes[i, 0] = _unit(np.asarray(cut_dir[i], dtype=np.float64)) * max(speed, 1e-6)
    columns = []
    u_knots = None
    for j in range(nv):
        control, knots = _bezier_chain_with_slopes(row_controls[:, j, :], u_params, slopes[:, j, :])
        columns.append(control)
        u_knots = knots
    controls = np.stack(columns, axis=1)
    controls[:, -1, 1] = 0.0
    controls[:, -2, 0] = controls[:, -1, 0]
    controls[:, -2, 2] = controls[:, -1, 2]
    controls[:, -2, 1] = np.maximum(np.abs(controls[:, -2, 1]), 1e-4)
    if u_knots is None or v_knots is None:
        raise RuntimeError("trim-blend patch produced no knots")
    return _nurbs_surface_from_controls(controls, u_knots, v_knots)


def _nurbs_curve_from_points(points: np.ndarray) -> rhino.NurbsCurve:
    samples = np.asarray(points, dtype=np.float64)
    if len(samples) < 4:
        samples = np.vstack(
            [
                samples[0],
                samples[0] * 0.67 + samples[-1] * 0.33,
                samples[0] * 0.33 + samples[-1] * 0.67,
                samples[-1],
            ]
        )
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
        raise RuntimeError(f"blend NURBS curve is invalid: {curve.IsValidWithLog()}")
    return curve


def _mirror_y(points: np.ndarray) -> np.ndarray:
    mirrored = np.array(points, dtype=np.float64, copy=True)
    mirrored[:, 1] *= -1.0
    return mirrored


def _angle_deg(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na <= 1e-15 or nb <= 1e-15:
        return 0.0
    cosine = float(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0))
    return math.degrees(math.acos(cosine))


def _surface_normal(surface: rhino.NurbsSurface, u: float, v: float) -> np.ndarray:
    domain_u = surface.Domain(0)
    domain_v = surface.Domain(1)
    normal = surface.NormalAt(domain_u.ParameterAt(float(u)), domain_v.ParameterAt(float(v)))
    return _unit(_as_vec(normal))


def _surface_partials(surface: rhino.NurbsSurface, u: float, v: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    domain_u = surface.Domain(0)
    domain_v = surface.Domain(1)
    ok, point, ders = surface.Evaluate(domain_u.ParameterAt(float(u)), domain_v.ParameterAt(float(v)), 1)
    if not ok:
        raise RuntimeError("surface derivative evaluate failed")
    return _as_xyz(point), _as_vec(ders[0]), _as_vec(ders[1])


def _g2_limit(hull_kappa: float) -> float:
    magnitude = abs(float(hull_kappa))
    if magnitude < G2_FLAT_CURVATURE_1_M:
        return G2_FLAT_LIMIT_1_M
    return G2_RELATIVE_LIMIT * magnitude


def _measure_seam(
    hull: _PortSurface,
    patch: rhino.NurbsSurface,
    blends: tuple[np.ndarray, ...],
    cut_uv: list[tuple[float, float]],
    hull_kappas: list[float],
) -> SeamReport:
    max_angle = 0.0
    max_kappa = 0.0
    max_ratio = 0.0
    failures = 0
    count = 0
    u_params = np.linspace(0.0, 1.0, len(blends))
    for i, ((u, v), blend) in enumerate(zip(cut_uv, blends)):
        if float(np.linalg.norm(blend[-1, :2] - blend[0, :2])) < 0.004:
            continue
        hull_n = _surface_normal(hull.surface, u, v)
        patch_n = _surface_normal(patch, float(u_params[i]), 0.0)
        if float(np.dot(hull_n, patch_n)) < 0.0:
            patch_n = -patch_n
        max_angle = max(max_angle, _angle_deg(hull_n, patch_n))
        hull_k = abs(float(hull_kappas[i]))
        blend_k = abs(float(_signed_curvature_xy(blend)[0])) if len(blend) >= 3 else 0.0
        mismatch = abs(hull_k - blend_k)
        max_kappa = max(max_kappa, mismatch)
        limit = _g2_limit(hull_k)
        max_ratio = max(max_ratio, mismatch / max(limit, 1e-9))
        if mismatch > limit + 1e-9:
            failures += 1
        count += 1
    return SeamReport(
        max_normal_angle_deg=float(max_angle),
        max_curvature_mismatch_1_m=float(max_kappa),
        sample_count=count,
        max_g2_ratio=float(max_ratio),
        g2_failures=int(failures),
    )


def _measure_centreline(patch: rhino.NurbsSurface, blends: tuple[np.ndarray, ...]) -> CentrelineReport:
    worst = 0.0
    used = 0
    u_params = np.linspace(0.0, 1.0, len(blends))
    for u, blend in zip(u_params, blends):
        if float(np.linalg.norm(blend[-1, :2] - blend[0, :2])) < 0.004:
            continue
        _p, _su, sv = _surface_partials(patch, float(u), 1.0)
        if float(np.linalg.norm(sv)) < 1e-8:
            continue
        angle = _angle_deg(sv, np.array([0.0, 1.0, 0.0]))
        angle = min(angle, 180.0 - angle)
        worst = max(worst, angle)
        used += 1
    return CentrelineReport(max_tangent_angle_deg=float(worst), sample_count=used)


def _measure_fairness(
    blends: tuple[np.ndarray, ...],
    grid: np.ndarray,
    radii: list[StemRadiusSample],
    setback_s: np.ndarray,
    cut: np.ndarray,
) -> PatchFairness:
    blend_rev = 0
    blend_jump = 0.0
    blend_max = 0.0
    mono = 0
    for curve in blends:
        if float(np.linalg.norm(curve[-1, :2] - curve[0, :2])) < 0.004:
            continue
        kappa = _signed_curvature_xy(curve)
        blend_rev += _reversals(kappa)
        mono += 1 if _monotone_failures(kappa) else 0
        blend_jump = max(blend_jump, _curvature_jump(kappa))
        if len(kappa):
            blend_max = max(blend_max, float(np.max(np.abs(kappa))))
    loft_jump = 0.0
    loft_rev = 0
    for j in range(grid.shape[1]):
        column = grid[:, j, :]
        kappa = _signed_curvature_xy(column)
        loft_jump = max(loft_jump, _curvature_jump(kappa))
        loft_rev += _reversals(kappa)
    radius_values = np.array([sample.radius_m for sample in radii], dtype=np.float64)
    return PatchFairness(
        blend_reversals=int(blend_rev),
        loft_reversals=int(loft_rev),
        max_blend_curvature_jump_1_m=float(blend_jump),
        max_loft_curvature_jump_1_m=float(loft_jump),
        blend_max_abs_curvature_1_m=float(blend_max),
        curvature_monotone_failures=int(mono),
        radius_reversals=int(_direction_reversals(radius_values, tol=1e-4)) if len(radius_values) else 0,
        setback_monotone=bool(np.all(np.diff(setback_s) >= -1e-12)),
        plan_half_breadth_local_minima=int(_local_minima(cut[:, 1])),
        plan_half_breadth_reversals=int(_direction_reversals(cut[:, 1])),
    )


def _sheer_cut_point(hull: _PortSurface, girth: float) -> np.ndarray:
    """Cut point on the sheer edge, measured aft from the stem head."""
    samples = []
    for u in np.linspace(1.0, 0.82, 91):
        point, _ = hull.evaluate(float(u), 1.0, 0)
        samples.append(point)
    points = np.vstack(samples)
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    target = min(float(girth), float(arc[-1]))
    index = int(np.searchsorted(arc, target))
    index = min(max(index, 1), len(points) - 1)
    span = max(float(arc[index] - arc[index - 1]), 1e-12)
    t = (target - float(arc[index - 1])) / span
    point = (1.0 - t) * points[index - 1] + t * points[index]
    return np.array([float(point[0]), max(float(point[1]), 0.0), float(point[2])], dtype=np.float64)


def _section_heights(z_bottom: float, z_sheer: float, spacing: float) -> np.ndarray:
    span = max(z_sheer - z_bottom, spacing)
    count = max(8, int(math.ceil(span / spacing)) + 1)
    heights = np.linspace(z_bottom, z_sheer, count)
    # Keep the stem head as its own closing section.
    if abs(float(heights[-1]) - z_sheer) > 1e-12:
        heights = np.append(heights, z_sheer)
    return heights


def apply_trim_blend(
    params: HullParameters,
    port: rhino.NurbsSurface,
) -> TrimBlendResult:
    """Trim-blend the default port surface. Does not rebuild the loft."""
    if params.experimental_forefoot:
        raise ValueError("trim_blend cannot be combined with experimental_forefoot")
    handles = resolve_handles(params)
    hull = _PortSurface(port)
    stem_xs, stem_zs = _stem_inverse(params)
    z_sheer = float(sheer_z(params, params.loa_m))
    z_start = float(keel_z(params, handles.wedge_start_x_m))
    z_bottom = min(z_start, float(handles.profile_taper_end_z_m))
    # The cut tapers out at the profile taper end. Start there, and never
    # below the wedge-start keel if that keel is the lower bound of the edit.
    z_bottom = float(handles.profile_taper_end_z_m)
    if z_bottom < z_start:
        z_bottom = z_start
    heights = _section_heights(z_bottom, z_sheer, float(handles.blend_section_spacing_m))

    cut_points = []
    cut_uv: list[tuple[float, float]] = []
    blends = []
    hull_kappas = []
    radii: list[StemRadiusSample] = []
    notices: list[TrimBlendNotice] = []
    for z in heights:
        z_here = float(z)
        girth = setback_at_z(handles, z_here, z_sheer)
        if z_here >= z_sheer - 1e-9:
            hit = _sheer_cut_point(hull, girth)
            # Sheer edge is v = 1. Recover u from x.
            u = float(np.interp(float(hit[0]), [hull.evaluate(float(uu), 1.0, 0)[0][0] for uu in np.linspace(0.82, 1.0, 40)], np.linspace(0.82, 1.0, 40)))
            v = 1.0
            used_girth = girth
            z_here = float(hit[2])
        else:
            hit, u, v, used_girth = hull.point_at_girth(z_here, girth)
        if used_girth + 1e-6 < girth:
            notices.append(
                TrimBlendNotice(
                    parameter="girth_setback_m",
                    requested=girth,
                    used=used_girth,
                    reason=f"waterline at z={z_here:.4f} is shorter than the requested setback",
                )
            )
        _point, tangent, kappa, _normal = hull.waterline_jet(u, v)
        hit = np.array([float(hit[0]), max(float(hit[1]), 0.0), z_here], dtype=np.float64)
        x_stem = float(params.loa_m) if abs(z_here - z_sheer) <= 1e-9 else _x_stem_at_z(z_here, stem_xs, stem_zs)
        stem = np.array([x_stem, 0.0, z_here], dtype=np.float64)
        if z_here >= z_sheer - 1e-9 or float(np.linalg.norm(stem[:2] - hit[:2])) < 0.004:
            blend = np.linspace(hit, stem, BLEND_SAMPLES)
            blend[:, 2] = z_here
            end_kappa = 0.0
            closure = 0.0
            heading = 0.0
        else:
            blend, end_kappa, closure, heading = build_g2_blend(hit, tangent, kappa, stem)
            if closure > CLOSURE_LIMIT_M or heading > HEADING_LIMIT_DEG:
                notices.append(
                    TrimBlendNotice(
                        parameter="blend_closure",
                        requested=0.0,
                        used=closure,
                        reason=(
                            f"z={z_here:.4f} blend closed {closure:.4e} m "
                            f"with heading error {heading:.3f} deg"
                        ),
                    )
                )
        cut_points.append(hit)
        cut_uv.append((u, v))
        blends.append(blend)
        hull_kappas.append(float(kappa))
        if abs(end_kappa) > 1e-6:
            radii.append(
                StemRadiusSample(
                    z_m=z_here,
                    radius_m=1.0 / abs(end_kappa),
                    chord_m=float(np.linalg.norm(stem - hit)),
                )
            )

    # Dense cut for export and the plan gate.
    dense_z = np.linspace(z_bottom, z_sheer, CUT_SAMPLES)
    dense_cut = []
    dense_s = []
    for z in dense_z:
        girth = setback_at_z(handles, float(z), z_sheer)
        hit, _u, _v, used = hull.point_at_girth(float(z), girth)
        dense_cut.append([float(hit[0]), max(float(hit[1]), 0.0), float(z)])
        dense_s.append(used)
    cut_port = np.asarray(dense_cut, dtype=np.float64)
    setback_s = np.asarray(dense_s, dtype=np.float64)
    # The sheer section closes on the stem head.
    sheer_hit = _sheer_cut_point(hull, float(handles.sheer_setback_m))
    cut_port[-1] = sheer_hit
    setback_s[-1] = float(handles.sheer_setback_m)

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

    grid = np.stack(blends, axis=0)
    grid[:, -1, 1] = 0.0
    cut_tangents = _cut_tangents(np.vstack(cut_points))
    _patch_from_square_grid.cut_tangents = cut_tangents
    patch_port = _patch_from_square_grid(grid)
    _patch_from_square_grid.cut_tangents = None
    starboard_controls = control_net_from_surface(patch_port)
    starboard_controls[:, :, 1] *= -1.0
    patch_starboard = surface_from_control_net(patch_port, starboard_controls)

    blend_tuple = tuple(np.array(curve, dtype=np.float64, copy=True) for curve in blends)
    seam = _measure_seam(hull, patch_port, blend_tuple, cut_uv, hull_kappas)
    centreline = _measure_centreline(patch_port, blend_tuple)
    report_radii = _radius_report(radii)
    fairness = _measure_fairness(blend_tuple, grid, report_radii, setback_s, cut_port)

    return TrimBlendResult(
        handles=handles,
        notices=tuple(notices),
        cut_port=cut_port,
        cut_starboard=_mirror_y(cut_port),
        stem_curve=stem_curve,
        blend_curves=blend_tuple,
        patch_port=patch_port,
        patch_starboard=patch_starboard,
        blend_nurbs=tuple(_nurbs_curve_from_points(curve) for curve in blend_tuple),
        cut_nurbs_port=_nurbs_curve_from_points(cut_port),
        cut_nurbs_starboard=_nurbs_curve_from_points(_mirror_y(cut_port)),
        stem_nurbs=_nurbs_curve_from_points(stem_curve),
        seam=seam,
        centreline=centreline,
        fairness=fairness,
        stem_radii=tuple(report_radii),
        loa_m=float(params.loa_m),
        setback_z_m=dense_z,
        setback_s_m=setback_s,
    )


def _radius_report(radii: list[StemRadiusSample]) -> list[StemRadiusSample]:
    if len(radii) <= RADIUS_REPORT_COUNT:
        return list(radii)
    indexes = np.linspace(0, len(radii) - 1, RADIUS_REPORT_COUNT)
    picked = []
    seen = set()
    for value in indexes:
        index = int(round(float(value)))
        if index not in seen:
            picked.append(radii[index])
            seen.add(index)
    return picked


def sample_untrimmed_point(
    surface: rhino.NurbsSurface,
    u: float,
    v: float,
) -> np.ndarray:
    """Evaluate the original hull. Used by the outside-the-cut identity gate."""
    return evaluate_surface(surface, float(u), float(v))


def trim_blend_export_payload(result: TrimBlendResult) -> dict[str, object]:
    """Cut and patch samples for the headless Rhino-core contract test."""
    patch = []
    nu, nv = 9, 7
    for i, u in enumerate(np.linspace(0.0, 1.0, nu)):
        row = []
        for v in np.linspace(0.0, 1.0, nv):
            point, _su, _sv = _surface_partials(result.patch_port, float(u), float(v))
            row.append([float(point[0]), float(point[1]), float(point[2])])
        patch.append(row)
    return {
        "loa_m": float(result.loa_m),
        "sheer_setback_m": float(result.handles.sheer_setback_m),
        "setback_z_m": [float(item) for item in result.setback_z_m],
        "setback_s_m": [float(item) for item in result.setback_s_m],
        "cut_port": result.cut_port.tolist(),
        "stem_curve": result.stem_curve.tolist(),
        "stem_head": [float(result.stem_curve[-1, 0]), 0.0, float(result.stem_curve[-1, 2])],
        "patch_port": patch,
        "blend_count": len(result.blend_curves),
    }


def write_trim_blend_layers(path, surfaces: dict, result: TrimBlendResult) -> None:
    """Add trim-blend layers to an existing hull .3dm and lock the reference."""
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

    add_surface(surfaces["port"], "Trimmed port hull", "bow::trimmed_hull")
    add_surface(surfaces["starboard"], "Trimmed starboard hull", "bow::trimmed_hull")
    add_surface(result.patch_port, "Port bow patch", "bow::patch")
    add_surface(result.patch_starboard, "Starboard bow patch", "bow::patch")
    add_curve(result.cut_nurbs_port, "Port cut curve", "bow::cut")
    add_curve(result.cut_nurbs_starboard, "Starboard cut curve", "bow::cut")
    add_curve(result.stem_nurbs, "Stem centreline", "bow::cut")
    for index, curve in enumerate(result.blend_nurbs):
        add_curve(curve, f"Blend curve {index:02d}", "bow::blend")
    add_surface(surfaces["port"], "Reference port hull", "bow::reference_hull", locked=True)
    add_surface(surfaces["starboard"], "Reference starboard hull", "bow::reference_hull", locked=True)
    for index in range(model.Layers.Count):
        if model.Layers[index].Name == "bow::reference_hull":
            model.Layers[index].IsLocked = True
    if not model.Write(str(path), 8):
        raise RuntimeError(f"failed to write {path}")
    path.write_bytes(canonicalize_3dm_bytes(path.read_bytes()))
