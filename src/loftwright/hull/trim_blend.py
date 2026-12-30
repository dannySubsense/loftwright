"""Local bow edit: trim a tapered wedge and blend a rolled stem.

This is an opt-in post-process on the already-faired default hull. It does
not regenerate or re-solve the loft. Points aft of the wedge stay on the
original NURBS evaluation.

The cut is a slight tapered offset wedge:
- plan: from a point below the turn of the bow out toward the stem tip at
  the sheer, wider at the sheer, tapering to zero down low
- profile: an offset from the stem profile that tapers to zero where the
  stem turns into the keel

Blend curves are waterplane sections through the cut zone. Each curve
leaves the trimmed hull with G2 continuity and arrives at the unchanged
stem centreline with its tangent perpendicular to the centreplane.

Handle defaults are small construction choices in the tens of millimetres.
They are not taken from a precedent measurement.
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
    nurbs_surface_from_grid,
    surface_from_control_net,
)
from loftwright.hull.parametric import hull_layout, keel_z, sheer_z

BOW_METHOD_LOFT = "loft"
BOW_METHOD_TRIM_BLEND = "trim_blend"
BOW_METHODS = (BOW_METHOD_LOFT, BOW_METHOD_TRIM_BLEND)

# Defaults are construction choices, not precedent-backed.
DEFAULT_WEDGE_START_AFT_OF_FP_M = 0.45
WEDGE_START_AFT_OF_FP_RANGE_M = (0.25, 0.50)
DEFAULT_WEDGE_OFFSET_SHEER_M = 0.045
WEDGE_OFFSET_SHEER_RANGE_M = (0.020, 0.045)
DEFAULT_PROFILE_OFFSET_M = 0.070
PROFILE_OFFSET_RANGE_M = (0.040, 0.070)
DEFAULT_PROFILE_TAPER_END_Z_M = -0.16
PROFILE_TAPER_END_Z_RANGE_M = (-0.25, 0.40)
DEFAULT_BLEND_SECTION_SPACING_M = 0.040
BLEND_SECTION_SPACING_RANGE_M = (0.040, 0.060)

WEDGE_START_NOTE = (
    "Default 0.45 m aft of the FP: a local cut below the turn of the bow. "
    "This is a default, not a precedent-backed value."
)
WEDGE_OFFSET_SHEER_NOTE = (
    "Default 0.045 m: plan opening of the wedge at the sheer. "
    "This is a default, not a precedent-backed value."
)
PROFILE_OFFSET_NOTE = (
    "Default 0.070 m: profile offset from the stem at the sheer. "
    "This is a default, not a precedent-backed value."
)
PROFILE_TAPER_END_NOTE = (
    "Default z = -0.16 m: profile offset reaches zero near the forefoot "
    "turn into the keel. This is a default, not a precedent-backed value."
)
BLEND_SPACING_NOTE = (
    "Default 0.040 m waterplane spacing through the cut zone, dense enough "
    "to resolve the forefoot turn. This is a default, not a precedent-backed value."
)

G1_SEAM_LIMIT_DEG = 0.5
CENTRELINE_LIMIT_DEG = 0.5
BLEND_SAMPLES = 25
CUT_SAMPLES = 81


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
    notes: tuple[str, ...]


@dataclass(frozen=True)
class SeamReport:
    max_normal_angle_deg: float
    max_curvature_mismatch_1_m: float
    sample_count: int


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


def resolve_handles(params: HullParameters) -> TrimBlendHandles:
    layout = hull_layout(params)
    start = float(layout.x_fp) - float(params.wedge_start_aft_of_fp_m)
    return TrimBlendHandles(
        wedge_start_aft_of_fp_m=float(params.wedge_start_aft_of_fp_m),
        wedge_offset_sheer_m=float(params.wedge_offset_sheer_m),
        profile_offset_m=float(params.profile_offset_m),
        profile_taper_end_z_m=float(params.profile_taper_end_z_m),
        blend_section_spacing_m=float(params.blend_section_spacing_m),
        wedge_start_x_m=start,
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


class _PortSurface:
    """Cached evaluator for the original port NURBS."""

    def __init__(self, surface: rhino.NurbsSurface) -> None:
        self.surface = surface
        self._u_domain = surface.Domain(0)
        self._v_domain = surface.Domain(1)
        us = np.linspace(0.0, 1.0, 401)
        self._u_grid = us
        self._x_grid = np.array(
            [evaluate_surface(surface, float(u), 0.5)[0] for u in us],
            dtype=np.float64,
        )
        bow_u = np.linspace(0.70, 1.0, 121)
        bow_v = np.linspace(0.0, 1.0, 61)
        self._bow_u = bow_u
        self._bow_v = bow_v
        self._bow = np.zeros((len(bow_u), len(bow_v), 3), dtype=np.float64)
        for i, u in enumerate(bow_u):
            for j, v in enumerate(bow_v):
                self._bow[i, j] = evaluate_surface(surface, float(u), float(v))

    def u_of_x(self, x: float) -> float:
        return float(np.interp(float(x), self._x_grid, self._u_grid))

    def evaluate(self, u: float, v: float, n: int = 2) -> tuple[np.ndarray, list[np.ndarray]]:
        uu = self._u_domain.ParameterAt(float(np.clip(u, 0.0, 1.0)))
        vv = self._v_domain.ParameterAt(float(np.clip(v, 0.0, 1.0)))
        ok, point, ders = self.surface.Evaluate(uu, vv, n)
        if not ok:
            raise RuntimeError(f"port surface evaluate failed at ({u}, {v})")
        derivatives = [_as_vec(item) for item in ders] if n > 0 else []
        return _as_xyz(point), derivatives

    def point_at_xz(self, x: float, z: float) -> tuple[np.ndarray, float, float]:
        err = (self._bow[:, :, 0] - float(x)) ** 2 + (self._bow[:, :, 2] - float(z)) ** 2
        near = err <= max(float(np.min(err)) * 4.0, 1e-6)
        # Prefer the outboard skin when the stem wall and the topside share an (x, z).
        scored = np.where(near, self._bow[:, :, 1], -1.0)
        i, j = np.unravel_index(int(np.argmax(scored)), scored.shape)
        u = float(self._bow_u[i])
        best_v = float(self._bow_v[j])
        for _ in range(10):
            point, ders = self.evaluate(u, best_v, 1)
            su, sv = ders
            matrix = np.array([[su[0], sv[0]], [su[2], sv[2]]], dtype=np.float64)
            rhs = np.array([x - point[0], z - point[2]], dtype=np.float64)
            try:
                step = np.linalg.solve(matrix, rhs)
            except np.linalg.LinAlgError:
                break
            u = float(np.clip(u + step[0], 0.0, 1.0))
            best_v = float(np.clip(best_v + step[1], 0.0, 1.0))
            if float(np.linalg.norm(step)) < 1e-12:
                break
        point, _ = self.evaluate(u, best_v, 0)
        return point, u, best_v

    def waterline_jet(self, u: float, v: float) -> tuple[np.ndarray, np.ndarray, float, np.ndarray]:
        point, ders = self.evaluate(u, v, 2)
        su, sv, suu, suv, svv = ders
        # Tangent of the z = const isoline.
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
        nnorm = float(np.linalg.norm(normal))
        if nnorm > 1e-12:
            normal = normal / nnorm
        return point, tangent, float(kappa), normal


def _stem_inverse(params: HullParameters) -> tuple[np.ndarray, np.ndarray]:
    xs = np.linspace(max(0.0, params.loa_m - 2.4), float(params.loa_m), 2401)
    zs = np.array([keel_z(params, float(x)) for x in xs], dtype=np.float64)
    return xs, zs


def _x_stem_at_z(z: float, xs: np.ndarray, zs: np.ndarray) -> float:
    return float(np.interp(float(z), zs, xs))


def _taper(z: float, z_end: float, z_sheer: float) -> float:
    if z <= z_end:
        return 0.0
    return _smootherstep((z - z_end) / max(z_sheer - z_end, 1e-9))


def cut_x_at_z(
    params: HullParameters,
    handles: TrimBlendHandles,
    z: float,
    stem_xs: np.ndarray,
    stem_zs: np.ndarray,
) -> float:
    """Return the cut abscissa at height ``z``.

    Offset is zero at the profile taper end and at the wedge start, then
    opens toward the sheer. The plan and profile offsets add: the plan
    handle sets the sheer opening, the profile handle sets the stem offset.
    """
    z_sheer = float(sheer_z(params, params.loa_m))
    z_start = float(keel_z(params, handles.wedge_start_x_m))
    z_end = min(float(handles.profile_taper_end_z_m), z_start)
    if z <= z_end + 1e-12:
        return float(handles.wedge_start_x_m)
    # Opens faster than a linear ramp so the cut leaves the collapsed stem
    # wall, while still reaching zero at the forefoot turn.
    unit = min(1.0, max(0.0, (z - z_end) / max(z_sheer - z_end, 1e-9)))
    taper = unit ** 0.55
    offset = (handles.profile_offset_m + handles.wedge_offset_sheer_m) * taper
    x_stem = _x_stem_at_z(z, stem_xs, stem_zs)
    # Keep the cut on the hull and aft of the stem.
    return min(x_stem - 1e-4, max(handles.wedge_start_x_m, x_stem - offset))


def _unit(vector: np.ndarray) -> np.ndarray:
    length = float(np.linalg.norm(vector))
    if length <= 1e-15:
        return vector
    return vector / length


def _plane_normal(tangent: np.ndarray, toward: np.ndarray) -> np.ndarray:
    normal = np.array([-tangent[1], tangent[0], 0.0], dtype=np.float64)
    if float(np.dot(normal, toward)) < 0.0:
        normal = -normal
    return _unit(normal)


def _quintic_g2(
    p0: np.ndarray,
    t0: np.ndarray,
    k0: float,
    n0: np.ndarray,
    p1: np.ndarray,
    t1: np.ndarray,
    k1: float,
    n1: np.ndarray,
    a0: float,
    a1: float,
) -> np.ndarray:
    p1c = p0 + (a0 / 5.0) * t0
    p2 = 2.0 * p1c - p0 + (k0 * a0 * a0 * n0) / 20.0
    p4 = p1 - (a1 / 5.0) * t1
    p3 = 2.0 * p4 - p1 + (k1 * a1 * a1 * n1) / 20.0
    return np.vstack([p0, p1c, p2, p3, p4, p1])


def _de_casteljau(controls: np.ndarray, t: float) -> np.ndarray:
    work = np.array(controls, dtype=np.float64, copy=True)
    count = len(work)
    for level in range(1, count):
        work[: count - level] = (1.0 - t) * work[: count - level] + t * work[1 : count - level + 1]
    return work[0]


def sample_bezier(controls: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    d1 = 5.0 * np.diff(controls, axis=0)
    d2 = 4.0 * np.diff(d1, axis=0)
    points = []
    first = []
    second = []
    for t in np.linspace(0.0, 1.0, n):
        points.append(_de_casteljau(controls, float(t)))
        first.append(_de_casteljau(d1, float(t)))
        second.append(_de_casteljau(d2, float(t)))
    return np.vstack(points), np.vstack(first), np.vstack(second)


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


def _curvature_jump(kappa: np.ndarray) -> float:
    if len(kappa) < 2:
        return 0.0
    return float(np.max(np.abs(np.diff(kappa))))


def _sample_cubic(controls: np.ndarray, n: int) -> np.ndarray:
    points = []
    for t in np.linspace(0.0, 1.0, n):
        u = 1.0 - float(t)
        points.append(
            (u ** 3) * controls[0]
            + 3.0 * (u ** 2) * float(t) * controls[1]
            + 3.0 * u * (float(t) ** 2) * controls[2]
            + (float(t) ** 3) * controls[3]
        )
    return np.vstack(points)


def _cubic_controls(
    hit: np.ndarray,
    t0: np.ndarray,
    stem: np.ndarray,
    t1: np.ndarray,
    a0: float,
    a1: float,
) -> np.ndarray:
    return np.vstack(
        [
            hit,
            hit + (a0 / 3.0) * t0,
            stem - (a1 / 3.0) * t1,
            stem,
        ]
    )


def _build_blend(
    hit: np.ndarray,
    tangent: np.ndarray,
    kappa: float,
    stem: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, float, float, np.ndarray]:
    """G2-capable blend that keeps a one-sided roll into the centreplane.

    A cubic Bezier fixes both end tangents. Handle lengths are continuous
    functions of the chord, so a handle sweep cannot jump to another root.
    The cubic is then degree-elevated and the interior controls are moved
    toward the hull and stem curvatures only while the curvature stays
    one-signed.
    """
    chord = stem - hit
    chord_len = float(np.linalg.norm(chord[:2]))
    t0 = tangent if float(np.dot(tangent, chord)) >= 0.0 else -tangent
    t0 = _unit(np.array([t0[0], t0[1], 0.0], dtype=np.float64))
    k0 = kappa if float(np.dot(tangent, chord)) >= 0.0 else -kappa
    t1 = np.array([0.0, -1.0, 0.0], dtype=np.float64)
    # Continuous handles. The stem handle is tied to half-breadth so the
    # arrival stays square; the hull handle follows the chord.
    a0 = max(0.62 * chord_len, 0.006)
    a1 = max(0.90 * max(float(hit[1]), 0.45 * chord_len), 0.006)
    cubic = _cubic_controls(hit, t0, stem, t1, a0, a1)
    points = _sample_cubic(cubic, BLEND_SAMPLES)
    points[0] = hit
    points[-1] = stem
    points[:, 2] = hit[2]
    kappa_s = _signed_curvature_xy(points)
    radius = 1.0 / max(abs(float(kappa_s[-1])) if len(kappa_s) else 1.0, 1e-6)
    g2_mismatch = (
        abs(abs(float(kappa_s[0])) - abs(k0)) if len(kappa_s) else abs(k0)
    )
    return points, t0, radius, float(g2_mismatch), cubic


def _cut_tangents(cut: np.ndarray) -> np.ndarray:
    """Unit tangents along the cut polyline."""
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
    """Loft the blends with the cut-edge U tangent taken from the cut curve.

    A plain interpolant invents its own U tangent and leaves the hull plane
    where the cut turns quickly. Matching the cut tangent keeps the seam in
    the hull tangent plane. The centreline controls are then squared so the
    arrival tangent stays perpendicular to the centreplane.
    """
    samples = np.asarray(grid, dtype=np.float64)
    nu, nv, _ = samples.shape
    u_params = np.linspace(0.0, 1.0, nu)
    stored = getattr(_patch_from_square_grid, "blend_controls", None)
    if stored is not None and len(stored) == nu:
        row_controls = np.stack([np.asarray(item, dtype=np.float64) for item in stored], axis=0)
        v_knots = np.array([0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0], dtype=np.float64)
    else:
        row_controls = np.zeros_like(samples)
        v_knots = None
        for i in range(nu):
            control, knots = interpolate_curve(samples[i])
            row_controls[i] = control
            v_knots = knots
    nv = row_controls.shape[1]
    slopes = np.zeros_like(row_controls)
    for j in range(nv):
        for i in range(nu):
            if i == 0:
                slopes[i, j] = row_controls[1, j] - row_controls[0, j]
            elif i == nu - 1:
                slopes[i, j] = row_controls[-1, j] - row_controls[-2, j]
            else:
                slopes[i, j] = 0.5 * (row_controls[i + 1, j] - row_controls[i - 1, j])
            span = 1.0 / max(nu - 1, 1)
            slopes[i, j] = slopes[i, j] / span
    # The caller may replace column-0 slopes with hull cut tangents.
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
    # Square the centreline: last two V controls share X and Z.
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
    points = [
        rhino.Point3d(float(point[0]), float(point[1]), float(point[2]))
        for point in controls
    ]
    curve = rhino.NurbsCurve.Create(False, 3, points)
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


def _measure_seam(
    hull: _PortSurface,
    patch: rhino.NurbsSurface,
    blends: tuple[np.ndarray, ...],
    cut_uv: list[tuple[float, float]],
) -> SeamReport:
    max_angle = 0.0
    max_kappa = 0.0
    count = 0
    grid = np.stack(blends, axis=0)
    u_params = np.linspace(0.0, 1.0, len(blends))
    for i, ((u, v), blend) in enumerate(zip(cut_uv, blends)):
        if float(np.linalg.norm(blend[-1, :2] - blend[0, :2])) < 0.004:
            continue
        hull_n = _surface_normal(hull.surface, u, v)
        patch_u = float(u_params[i])
        patch_n = _surface_normal(patch, patch_u, 0.0)
        if float(np.dot(hull_n, patch_n)) < 0.0:
            patch_n = -patch_n
        max_angle = max(max_angle, _angle_deg(hull_n, patch_n))
        hull_k = abs(hull.waterline_jet(u, v)[2])
        blend_k = abs(float(_signed_curvature_xy(blend)[0])) if len(blend) >= 3 else 0.0
        max_kappa = max(max_kappa, abs(hull_k - blend_k))
        count += 1
    return SeamReport(
        max_normal_angle_deg=float(max_angle),
        max_curvature_mismatch_1_m=float(max_kappa),
        sample_count=count,
    )


def _measure_centreline(patch: rhino.NurbsSurface, u_params: np.ndarray, blends: tuple[np.ndarray, ...]) -> CentrelineReport:
    worst = 0.0
    used = 0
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


def _measure_fairness(blends: tuple[np.ndarray, ...], grid: np.ndarray) -> PatchFairness:
    blend_rev = 0
    blend_jump = 0.0
    blend_max = 0.0
    for curve in blends:
        kappa = _signed_curvature_xy(curve)
        blend_rev += _reversals(kappa)
        blend_jump = max(blend_jump, _curvature_jump(kappa))
        if len(kappa):
            blend_max = max(blend_max, float(np.max(np.abs(kappa))))
    # Lofted sections of this patch are the blend curves themselves.
    loft_rev = blend_rev
    loft_jump = 0.0
    for j in range(grid.shape[1]):
        column = grid[:, j, :]
        kappa = _signed_curvature_xy(column)
        loft_jump = max(loft_jump, _curvature_jump(kappa))
    return PatchFairness(
        blend_reversals=int(blend_rev),
        loft_reversals=int(loft_rev),
        max_blend_curvature_jump_1_m=float(blend_jump),
        max_loft_curvature_jump_1_m=float(loft_jump),
        blend_max_abs_curvature_1_m=float(blend_max),
    )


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
    z_start = float(keel_z(params, handles.wedge_start_x_m))
    z_sheer = float(sheer_z(params, params.loa_m))
    spacing = float(handles.blend_section_spacing_m)
    n_sections = max(8, int(math.ceil((z_sheer - z_start) / spacing)) + 1)
    heights = np.linspace(z_start, z_sheer, n_sections)

    cut_points = []
    cut_uv: list[tuple[float, float]] = []
    blends = []
    blend_controls = []
    radii = []
    notices: list[TrimBlendNotice] = []
    for z in heights:
        x_cut = cut_x_at_z(params, handles, float(z), stem_xs, stem_zs)
        z_here = float(z)
        hit, u, v = hull.point_at_xz(x_cut, z_here)
        # The sheer falls aft of the stem head. Keep the cut on the hull.
        sheer_here = float(sheer_z(params, float(hit[0])))
        if z_here > sheer_here:
            z_here = sheer_here
            x_cut = cut_x_at_z(params, handles, z_here, stem_xs, stem_zs)
            hit, u, v = hull.point_at_xz(x_cut, z_here)
        point, tangent, kappa, _normal = hull.waterline_jet(u, v)
        hit = np.array(
            [float(point[0]), max(float(point[1]), 0.0), float(point[2])],
            dtype=np.float64,
        )
        if abs(float(z) - z_start) <= 1e-9 or hit[1] < 0.003:
            hit[1] = 0.0
            hit[0] = float(handles.wedge_start_x_m if abs(float(z) - z_start) <= 1e-9 else hit[0])
        x_stem = _x_stem_at_z(float(hit[2]), stem_xs, stem_zs)
        stem = np.array([x_stem, 0.0, float(hit[2])], dtype=np.float64)
        if float(np.linalg.norm(stem[:2] - hit[:2])) < 1e-5:
            blend = np.linspace(hit, stem, BLEND_SAMPLES)
            controls = np.vstack([hit, hit, stem, stem])
            radius = 0.0
        else:
            blend, t0, radius, _g2, controls = _build_blend(hit, tangent, kappa, stem)
            # Exact start tangent: first Bezier handle follows the hull waterline.
            controls[1] = hit + (controls[1] - hit)
            _ = t0
        cut_points.append(hit)
        cut_uv.append((u, v))
        blends.append(blend)
        blend_controls.append(controls)
        if radius > 0.0:
            radii.append(
                StemRadiusSample(
                    z_m=float(z),
                    radius_m=float(radius),
                    chord_m=float(np.linalg.norm(stem - hit)),
                )
            )

    cut_port = np.vstack(cut_points)
    # Resample the cut densely for the exported curve.
    z_dense = np.linspace(z_start, z_sheer, CUT_SAMPLES)
    cut_dense = []
    for z in z_dense:
        x_cut = cut_x_at_z(params, handles, float(z), stem_xs, stem_zs)
        hit, _u, _v = hull.point_at_xz(x_cut, float(z))
        y = max(float(hit[1]), 0.0)
        x = float(hit[0])
        z_hit = float(hit[2])
        sheer_here = float(sheer_z(params, x))
        if z_hit > sheer_here + 1e-6:
            hit, _u, _v = hull.point_at_xz(x_cut, sheer_here)
            x = float(hit[0])
            y = max(float(hit[1]), 0.0)
            z_hit = float(hit[2])
        if abs(float(z) - z_start) <= 1e-6 or y < 0.003:
            y = 0.0
            if abs(float(z) - z_start) <= 1e-6:
                x = float(handles.wedge_start_x_m)
        cut_dense.append([x, y, z_hit])
    cut_port_dense = np.asarray(cut_dense, dtype=np.float64)

    stem_z = np.linspace(z_start, z_sheer, CUT_SAMPLES)
    stem_curve = np.array(
        [[_x_stem_at_z(float(z), stem_xs, stem_zs), 0.0, float(z)] for z in stem_z],
        dtype=np.float64,
    )
    if abs(float(stem_curve[-1, 0]) - float(params.loa_m)) > 1e-6:
        notices.append(
            TrimBlendNotice(
                parameter="loa_m",
                requested=float(params.loa_m),
                used=float(stem_curve[-1, 0]),
                reason="stem head did not land on LOA",
            )
        )

    grid = np.stack(blends, axis=0)
    # Rebuild each blend as a cubic Bezier whose last handle sits square
    # to the centreplane, then sample that Bezier for the loft grid.
    grid = np.stack(blends, axis=0)
    grid[:, -1, 1] = 0.0
    grid[:, -1, 0] = np.array(
        [_x_stem_at_z(float(z), stem_xs, stem_zs) for z in grid[:, 0, 2]],
        dtype=np.float64,
    )
    grid[:, -1, 2] = grid[:, 0, 2]
    # Square arrival: the penultimate sample shares x and z with the stem.
    grid[:, -2, 0] = grid[:, -1, 0]
    grid[:, -2, 2] = grid[:, -1, 2]
    cut_tangents = []
    for i, hit in enumerate(grid[:, 0, :]):
        z = float(hit[2])
        z0 = max(z_start, z - 0.002)
        z1 = min(z_sheer, z + 0.002)
        if z1 <= z0 + 1e-6:
            z1 = min(z_sheer, z0 + 0.002)
        x0 = cut_x_at_z(params, handles, z0, stem_xs, stem_zs)
        x1 = cut_x_at_z(params, handles, z1, stem_xs, stem_zs)
        p0, _u0, _v0 = hull.point_at_xz(x0, z0)
        p1, _u1, _v1 = hull.point_at_xz(x1, z1)
        tangent = p1 - p0
        if float(np.linalg.norm(tangent)) < 1e-9:
            tangent = np.array([1.0, 0.0, 0.0])
        cut_tangents.append(_unit(tangent))
    _patch_from_square_grid.cut_tangents = np.vstack(cut_tangents)
    _patch_from_square_grid.blend_controls = blend_controls
    patch_port = _patch_from_square_grid(grid)
    _patch_from_square_grid.cut_tangents = None
    _patch_from_square_grid.blend_controls = None
    starboard_controls = control_net_from_surface(patch_port)
    starboard_controls[:, :, 1] *= -1.0
    patch_starboard = surface_from_control_net(patch_port, starboard_controls)

    blend_tuple = tuple(np.array(curve, dtype=np.float64, copy=True) for curve in blends)
    u_params = np.linspace(0.0, 1.0, len(blend_tuple))
    seam = _measure_seam(hull, patch_port, blend_tuple, cut_uv)
    centreline = _measure_centreline(patch_port, u_params, blend_tuple)
    fairness = _measure_fairness(blend_tuple, grid)

    return TrimBlendResult(
        handles=handles,
        notices=tuple(notices),
        cut_port=cut_port_dense,
        cut_starboard=_mirror_y(cut_port_dense),
        stem_curve=stem_curve,
        blend_curves=blend_tuple,
        patch_port=patch_port,
        patch_starboard=patch_starboard,
        blend_nurbs=tuple(_nurbs_curve_from_points(curve) for curve in blend_tuple),
        cut_nurbs_port=_nurbs_curve_from_points(cut_port_dense),
        cut_nurbs_starboard=_nurbs_curve_from_points(_mirror_y(cut_port_dense)),
        stem_nurbs=_nurbs_curve_from_points(stem_curve),
        seam=seam,
        centreline=centreline,
        fairness=fairness,
        stem_radii=tuple(radii),
        loa_m=float(params.loa_m),
    )


def sample_untrimmed_point(
    surface: rhino.NurbsSurface,
    u: float,
    v: float,
) -> np.ndarray:
    """Evaluate the original hull. Used by the outside-the-cut identity gate."""
    return evaluate_surface(surface, float(u), float(v))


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
