"""Plan-half-breadth cut for the opt-in trim-blend bow.

This is a local edit definition on the already-faired default hull. It does
not regenerate the loft, and it does not build the bow surface. The bow
surface is made in Rhino by ``LoftwrightTrimBlendBow``.

The cut is one plan half-breadth ``h(z)``. The default stem half-breadth
itself rises to about 14 mm near z = 0 and then falls, so ``h(z)`` is the
stem running maximum plus a smootherstep opening. The opening is zero at
the profile taper end, reaches the peak opening at the plan peak, and
closes only above that peak. Each cut point is the hull waterline point
whose half-breadth equals ``h(z)``. Girth ``s(z)`` is the distance from the
stem to that point, and it is reported only.

A dip is the drop below the running maximum half-breadth from the forefoot
to the peak. Closing above the peak is required. A rise after that closing
has started is not.

Handle defaults are construction choices, not precedent measurements.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import rhino3dm as rhino

from loftwright.domain.hull import HullParameters
from loftwright.hull.nurbs import evaluate_surface, interpolate_curve
from loftwright.hull.parametric import hull_layout, keel_z, sheer_z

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
    "Default 0.45 m aft of the FP: a local cut below the turn of the bow. "
    "This is a default, not a precedent-backed value."
)
WEDGE_OFFSET_SHEER_NOTE = (
    "Default 0.008 m: added to the profile offset to make the peak plan "
    "opening. This is a default, not a precedent-backed value."
)
PROFILE_OFFSET_NOTE = (
    "Default 0.012 m: added to the sheer offset to make the peak plan "
    "opening 0.020 m. The cut is defined by that half-breadth, not by a "
    "girth setback. This is a default, not a precedent-backed value."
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
    sheer_setback_m: float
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
        wedge_start_x_m=start,
        sheer_setback_m=sheer_setback,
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
    """Cached evaluator for the original port NURBS."""

    def __init__(self, surface: rhino.NurbsSurface) -> None:
        self.surface = surface
        self._u_domain = surface.Domain(0)
        self._v_domain = surface.Domain(1)
        self._waterlines: dict[float, np.ndarray] = {}
        us = np.linspace(0.80, 1.0, 401)
        self._stem_u = us
        stem = np.vstack([self.evaluate(float(u), 0.0, 0)[0] for u in us])
        self._stem_z = stem[:, 2]
        self._stem_xyz = stem

    def evaluate(self, u: float, v: float, n: int = 0) -> tuple[np.ndarray, list[np.ndarray]]:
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

    def waterline(self, z: float) -> np.ndarray:
        """Stem-to-aft waterline, including the stem-station crossing."""
        key = round(float(z), 6)
        cached = self._waterlines.get(key)
        if cached is not None:
            return cached
        stem, u_stem = self.stem_at_z(z)
        points = [np.array([float(stem[0]), max(float(stem[1]), 0.0), float(z)])]
        # Fine station spacing near the stem. A coarse first step cuts the
        # corner of the stem wall and pulls the cut inboard.
        u_stop = max(0.72, u_stem - 0.28)
        for u in np.linspace(u_stem, u_stop, 280):
            hit = self._outboard_hit(float(u), float(z))
            if hit is None:
                continue
            point = hit[0]
            if float(point[0]) < float(points[-1][0]) - 1e-4:
                points.append(np.array([float(point[0]), max(float(point[1]), 0.0), float(z)]))
        packed = np.vstack(points)
        self._waterlines[key] = packed
        return packed

    def _outboard_hit(self, u: float, z: float) -> tuple[np.ndarray, float] | None:
        prev = None
        hits: list[tuple[np.ndarray, float]] = []
        for v in np.linspace(0.0, 1.0, 97):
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

    def point_at_girth(self, z: float, girth: float) -> tuple[np.ndarray, float]:
        points = self.waterline(z)
        if len(points) == 1 or girth <= 1e-9:
            return points[0].copy(), 0.0
        seg = np.linalg.norm(np.diff(points[:, :2], axis=0), axis=1)
        arc = np.concatenate([[0.0], np.cumsum(seg)])
        target = min(float(girth), float(arc[-1]))
        index = int(np.searchsorted(arc, target))
        index = min(max(index, 1), len(points) - 1)
        span = max(float(arc[index] - arc[index - 1]), 1e-12)
        t = (target - float(arc[index - 1])) / span
        point = (1.0 - t) * points[index - 1] + t * points[index]
        point = np.array([float(point[0]), max(float(point[1]), 0.0), float(z)], dtype=np.float64)
        return point, target

    def point_at_half_breadth(self, z: float, half_breadth: float) -> tuple[np.ndarray, float]:
        """First waterline point, walking aft from the stem, at this half-breadth."""
        points = self.waterline(z)
        target = float(half_breadth)
        if target <= float(points[0, 1]) + 1e-12:
            return points[0].copy(), 0.0
        seg = np.linalg.norm(np.diff(points[:, :2], axis=0), axis=1)
        arc = np.concatenate([[0.0], np.cumsum(seg)])
        for index in range(1, len(points)):
            y0 = float(points[index - 1, 1])
            y1 = float(points[index, 1])
            if y1 + 1e-15 < target:
                continue
            span = max(y1 - y0, 1e-15)
            t = (target - y0) / span
            t = min(1.0, max(0.0, t))
            point = (1.0 - t) * points[index - 1] + t * points[index]
            girth = float(arc[index - 1] + t * (arc[index] - arc[index - 1]))
            point = np.array([float(point[0]), max(float(point[1]), 0.0), float(z)], dtype=np.float64)
            return point, girth
        return points[-1].copy(), float(arc[-1])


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


def _sheer_edge_points(hull: _PortSurface) -> np.ndarray:
    samples = [hull.evaluate(float(u), 1.0, 0)[0] for u in np.linspace(1.0, 0.82, 91)]
    return np.vstack(samples)


def _sheer_cut_point(hull: _PortSurface, half_breadth: float) -> tuple[np.ndarray, float]:
    points = _sheer_edge_points(hull)
    target = float(half_breadth)
    seg = np.linalg.norm(np.diff(points, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    if target <= float(points[0, 1]) + 1e-12:
        point = np.array([float(points[0, 0]), max(float(points[0, 1]), 0.0), float(points[0, 2])])
        return point, 0.0
    for index in range(1, len(points)):
        y0 = float(points[index - 1, 1])
        y1 = float(points[index, 1])
        if y1 + 1e-15 < target:
            continue
        span = max(y1 - y0, 1e-15)
        t = min(1.0, max(0.0, (target - y0) / span))
        point = (1.0 - t) * points[index - 1] + t * points[index]
        girth = float(arc[index - 1] + t * (arc[index] - arc[index - 1]))
        packed = np.array(
            [float(point[0]), max(float(point[1]), 0.0), float(point[2])],
            dtype=np.float64,
        )
        return packed, girth
    point = np.array([float(points[-1, 0]), max(float(points[-1, 1]), 0.0), float(points[-1, 2])])
    return point, float(arc[-1])


def measure_cut_plan(cut: np.ndarray, setback_s: np.ndarray) -> CutPlanReport:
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
    setback = np.asarray(setback_s, dtype=np.float64)
    setback_monotone = bool(len(setback) < 2 or np.all(np.diff(setback) >= -1e-12))
    return CutPlanReport(
        setback_monotone=setback_monotone,
        peak_z_m=float(z[peak]),
        forefoot_local_minima=int(forefoot_minima),
        closing_rises=int(closing_rises),
        closing_reversal_required=bool(peak < len(y) - 1 and y[-1] < y[peak] - PLAN_TOL_M),
        max_forefoot_drop_m=float(max_drop),
        max_closing_rise_m=float(max_rise),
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
    z_start = float(keel_z(params, handles.wedge_start_x_m))
    requested_bottom = float(handles.profile_taper_end_z_m)
    z_bottom = requested_bottom
    notices: list[TrimBlendNotice] = []
    if z_bottom < z_start:
        notices.append(
            TrimBlendNotice(
                parameter="profile_taper_end_z_m",
                requested=requested_bottom,
                used=z_start,
                reason="clamped to keel z at the wedge start",
            )
        )
        z_bottom = z_start
    z_peak = z_sheer - PEAK_BELOW_SHEER_M
    if z_peak <= z_bottom + 1e-9:
        raise ValueError(
            f"profile taper end z={z_bottom:.4f} m leaves no rise to the plan peak "
            f"at z={z_peak:.4f} m"
        )

    rise_z = np.linspace(z_bottom, z_peak, RISE_SAMPLES)
    close_z = np.linspace(z_peak, z_sheer, CLOSE_SAMPLES)[1:]
    dense_z = np.concatenate([rise_z, close_z])
    dense_cut = []
    dense_s = []
    stem_run = 0.0
    for z in dense_z:
        stem_point, _ = hull.stem_at_z(float(z))
        stem_run = max(stem_run, float(stem_point[1]))
        opening = plan_opening_at_z(
            float(handles.sheer_setback_m),
            float(z),
            z_bottom,
            z_peak,
            z_sheer,
        )
        half_breadth = stem_run + opening
        if abs(float(z) - z_sheer) <= 1e-12:
            hit, used = _sheer_cut_point(hull, half_breadth)
        else:
            hit, used = hull.point_at_half_breadth(float(z), half_breadth)
        if abs(float(hit[1]) - half_breadth) > 1e-6:
            raise RuntimeError(
                f"waterline at z={float(z):.4f} cannot reach plan half-breadth "
                f"{half_breadth:.6f} m; reached {float(hit[1]):.6f} m"
            )
        dense_cut.append([float(hit[0]), max(float(hit[1]), 0.0), float(hit[2])])
        dense_s.append(used)
    cut_port = np.asarray(dense_cut, dtype=np.float64)
    setback_s = np.asarray(dense_s, dtype=np.float64)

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
    plan = measure_cut_plan(cut_port, setback_s)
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
        setback_z_m=dense_z,
        setback_s_m=setback_s,
    )


def sample_untrimmed_point(surface: rhino.NurbsSurface, u: float, v: float) -> np.ndarray:
    """Evaluate the original hull. Used by the outside-the-cut identity gate."""
    return evaluate_surface(surface, float(u), float(v))


def trim_blend_export_payload(result: TrimBlendResult) -> dict[str, object]:
    """Cut samples and ribbon inputs for the headless contract test."""
    return {
        "loa_m": float(result.loa_m),
        "sheer_setback_m": float(result.handles.sheer_setback_m),
        "setback_z_m": [float(item) for item in result.setback_z_m],
        "setback_s_m": [float(item) for item in result.setback_s_m],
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
