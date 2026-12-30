"""Baseline fairness measurements for the 39 ft loft.

Each curve report stores the sampled abscissa, ordinate, and signed
curvature so a later incremental nudge tool can redraw a before/after
graph without recomputing the sampling convention.

Non-regression uses a documented +5% relative tolerance, plus a small
absolute floor so a near-zero baseline cannot fail on round-off.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.domain.hydrostatics import SectionCurve
from loftwright.fairing.diagnostics import CURVATURE_NOISE_TOL_1_M
from loftwright.fairing.rabl import DEFAULT_DIAGONALS, extract_diagonal_curves
from loftwright.hull.generator import generate_hull, keel_z, sheer_z
from loftwright.hull.nurbs import evaluate_surface
from loftwright.hull.parametric import half_section_yz, hull_layout

WATERLINE_Z_M = (-0.40, -0.30, -0.20, -0.10, 0.0, 0.40, 0.90)
DENSE_SAMPLES = 180
RELATIVE_TOLERANCE = 0.05
ABS_CURVATURE_FLOOR = 1e-4
ABS_SLOPE_FLOOR = 1e-4
ABS_ANGLE_FLOOR_DEG = 0.05
FLAT_SLOPE_TOL = 0.01
FLAT_RUN_MIN_M = 0.25


@dataclass(frozen=True)
class CurveFairnessSample:
    """One sampled fairness curve, reusable by a later nudge tool."""

    name: str
    kind: str
    abscissa: tuple[float, ...]
    ordinate: tuple[float, ...]
    curvature_1_m: tuple[float, ...]
    max_abs_curvature_1_m: float
    rms_curvature_1_m: float
    max_slope_jump: float
    sign_changes: int
    g1_worst_angle_deg: float


def _as_tuple(values: np.ndarray) -> tuple[float, ...]:
    return tuple(float(v) for v in values)


def _slope_jump(x: np.ndarray, v: np.ndarray) -> float:
    if len(x) < 3:
        return 0.0
    dx = np.diff(x)
    keep = dx > 1e-12
    if int(np.count_nonzero(keep)) < 2:
        return 0.0
    slopes = np.diff(v)[keep] / dx[keep]
    return float(np.max(np.abs(np.diff(slopes)))) if len(slopes) >= 2 else 0.0


def _g1_worst_angle_deg(x: np.ndarray, v: np.ndarray) -> float:
    if len(x) < 3:
        return 0.0
    worst = 0.0
    for i in range(1, len(x) - 1):
        a = np.array([x[i] - x[i - 1], v[i] - v[i - 1]], dtype=np.float64)
        b = np.array([x[i + 1] - x[i], v[i + 1] - v[i]], dtype=np.float64)
        na = float(np.linalg.norm(a))
        nb = float(np.linalg.norm(b))
        if na <= 1e-12 or nb <= 1e-12:
            continue
        cos = float(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0))
        worst = max(worst, math.degrees(math.acos(cos)))
    return worst


def _sign_changes(kappa: np.ndarray) -> int:
    signs: list[int] = []
    for value in kappa:
        if abs(float(value)) < CURVATURE_NOISE_TOL_1_M:
            continue
        signs.append(1 if value > 0.0 else -1)
    count = 0
    for i in range(1, len(signs)):
        if signs[i] != signs[i - 1]:
            count += 1
    return count


def _ordered_curvature(x: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Menger curvature on the given polyline order. Does not sort."""
    xs = np.asarray(x, dtype=np.float64)
    vs = np.asarray(v, dtype=np.float64)
    if len(xs) < 3:
        return np.zeros(0, dtype=np.float64)
    kappas = []
    for i in range(1, len(xs) - 1):
        ax, ay = xs[i] - xs[i - 1], vs[i] - vs[i - 1]
        bx, by = xs[i + 1] - xs[i], vs[i + 1] - vs[i]
        la = math.hypot(ax, ay)
        lb = math.hypot(bx, by)
        lc = math.hypot(xs[i + 1] - xs[i - 1], vs[i + 1] - vs[i - 1])
        denom = la * lb * lc
        if denom <= 1e-18:
            kappas.append(0.0)
        else:
            kappas.append(2.0 * (ax * by - ay * bx) / denom)
    return np.asarray(kappas, dtype=np.float64)


def curve_fairness_sample(name: str, kind: str, x: np.ndarray, v: np.ndarray) -> CurveFairnessSample:
    """Measure one planar curve. ``x`` and ``v`` share the drawing plane."""
    xs = np.asarray(x, dtype=np.float64)
    vs = np.asarray(v, dtype=np.float64)
    kappa = _ordered_curvature(xs, vs)
    abs_k = np.abs(kappa) if len(kappa) else np.zeros(1)
    max_abs = float(np.max(abs_k)) if len(kappa) else 0.0
    rms = float(math.sqrt(float(np.mean(kappa ** 2)))) if len(kappa) else 0.0
    return CurveFairnessSample(
        name=name,
        kind=kind,
        abscissa=_as_tuple(xs),
        ordinate=_as_tuple(vs),
        curvature_1_m=_as_tuple(kappa),
        max_abs_curvature_1_m=max_abs,
        rms_curvature_1_m=rms,
        max_slope_jump=_slope_jump(xs, vs),
        sign_changes=_sign_changes(kappa),
        g1_worst_angle_deg=_g1_worst_angle_deg(xs, vs),
    )


def _section_y_at_z(section: np.ndarray, z_target: float) -> float | None:
    hits: list[float] = []
    for i in range(len(section) - 1):
        z0, z1 = float(section[i, 1]), float(section[i + 1, 1])
        if (z0 - z_target) * (z1 - z_target) <= 0.0 and z0 != z1:
            t = (z_target - z0) / (z1 - z0)
            hits.append(float(section[i, 0] + t * (section[i + 1, 0] - section[i, 0])))
        elif abs(z0 - z_target) <= 1e-9:
            hits.append(float(section[i, 0]))
    return max(hits) if hits else None


def sample_design_waterline(params: HullParameters, z: float, n: int = DENSE_SAMPLES) -> tuple[np.ndarray, np.ndarray]:
    """Sample one design waterline at ``n`` stations."""
    layout = hull_layout(params)
    x_end = layout.x_fp if z <= 1e-9 else layout.x_bow
    xs = np.linspace(layout.x_stern, x_end, n)
    ys = []
    kept_x = []
    for x in xs:
        y = _section_y_at_z(half_section_yz(params, float(x)), float(z))
        if y is None:
            continue
        kept_x.append(float(x))
        ys.append(float(y))
    return np.asarray(kept_x, dtype=np.float64), np.asarray(ys, dtype=np.float64)


def sample_nurbs_isocurve(surface, *, u: float | None = None, v: float | None = None, n: int = DENSE_SAMPLES) -> np.ndarray:
    """Sample a lofted u- or v-isocurve as an ``(n, 3)`` polyline."""
    ts = np.linspace(0.0, 1.0, n)
    pts = np.zeros((n, 3), dtype=np.float64)
    for i, t in enumerate(ts):
        if u is not None:
            pts[i] = evaluate_surface(surface, float(u), float(t))
        else:
            pts[i] = evaluate_surface(surface, float(t), float(v))
    return pts


def _nurbs_waterline(surface, z: float, n: int = DENSE_SAMPLES, n_v: int = 80) -> tuple[np.ndarray, np.ndarray]:
    us = np.linspace(0.0, 1.0, n)
    vs = np.linspace(0.0, 1.0, n_v)
    xs: list[float] = []
    ys: list[float] = []
    for u in us:
        curve = np.vstack([evaluate_surface(surface, float(u), float(v)) for v in vs])
        y = _section_y_at_z(np.column_stack([curve[:, 1], curve[:, 2]]), float(z))
        if y is None:
            continue
        xs.append(float(curve[0, 0]))
        ys.append(float(y))
    return np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)


def _flat_run_length_m(xs: np.ndarray, zs: np.ndarray, tc: float) -> float:
    """Longest near-flat run on the rising rocker, away from maximum draft."""
    if len(xs) < 2:
        return 0.0
    longest = 0.0
    run = 0.0
    for i in range(1, len(xs)):
        dx = float(xs[i] - xs[i - 1])
        slope = abs(float(zs[i] - zs[i - 1]) / max(dx, 1e-12))
        near_bottom = float(zs[i]) <= -float(tc) + 0.04
        if slope < FLAT_SLOPE_TOL and not near_bottom:
            run += dx
            longest = max(longest, run)
        else:
            run = 0.0
    return longest


def measure_hull_fairness(
    params: HullParameters | None = None,
    *,
    n_stations: int = 21,
    n_points: int = 13,
) -> dict[str, object]:
    """Measure the fairness baseline for one hull."""
    params = HullParameters.reference_39ft() if params is None else params
    generated = generate_hull(params, n_stations=n_stations, n_points_per_half_station=n_points)
    layout = hull_layout(params)
    port = generated.surfaces["port"]
    curves: list[CurveFairnessSample] = []

    for z in WATERLINE_Z_M:
        xs, ys = sample_design_waterline(params, z, DENSE_SAMPLES)
        if len(xs) >= 3:
            curves.append(curve_fairness_sample(f"design WL z={z:.2f}", "waterline", xs, ys))
        nxs, nys = _nurbs_waterline(port, z, DENSE_SAMPLES)
        if len(nxs) >= 3:
            curves.append(curve_fairness_sample(f"WL z={z:.2f}", "waterline_nurbs", nxs, nys))

    stations = []
    for i, row in enumerate(generated.station_grids["port"]):
        stations.append(
            SectionCurve(
                kind="station",
                offset_m=float(row[0, 0]),
                points=tuple((float(p[0]), float(p[1]), float(p[2])) for p in row),
            )
        )
        curves.append(
            curve_fairness_sample(
                f"station x={float(row[0, 0]):.3f}",
                "station",
                row[:, 1],
                row[:, 2],
            )
        )
    diagonals = extract_diagonal_curves(tuple(stations), DEFAULT_DIAGONALS)
    for curve in diagonals:
        xs = np.array([hit.station_x_m for hit in curve.points], dtype=np.float64)
        ss = np.array([hit.s_m for hit in curve.points], dtype=np.float64)
        if len(xs) >= 3:
            curves.append(curve_fairness_sample(curve.spec.name, "diagonal", xs, ss))

    keel_x = np.linspace(layout.x_stern, layout.x_bow, DENSE_SAMPLES)
    keel_zs = np.array([keel_z(params, float(x)) for x in keel_x], dtype=np.float64)
    curves.append(curve_fairness_sample("keel", "keel", keel_x, keel_zs))
    sheer_zs = np.array([sheer_z(params, float(x)) for x in keel_x], dtype=np.float64)
    curves.append(curve_fairness_sample("sheer", "sheer", keel_x, sheer_zs))

    for u in np.linspace(0.0, 1.0, 11):
        pts = sample_nurbs_isocurve(port, u=float(u), n=DENSE_SAMPLES)
        if float(np.max(pts[:, 1])) < 0.02:
            continue
        curves.append(curve_fairness_sample(f"u={u:.2f}", "u_isocurve", pts[:, 1], pts[:, 2]))
    for v in (0.0, 0.25, 0.50, 0.75, 1.0):
        pts = sample_nurbs_isocurve(port, v=float(v), n=DENSE_SAMPLES)
        curves.append(curve_fairness_sample(f"v={v:.2f}", "v_isocurve", pts[:, 0], pts[:, 2]))

    waterlines = [c for c in curves if c.kind == "waterline_nurbs"]
    station_curves = [c for c in curves if c.kind == "station"]
    diagonal_curves = [c for c in curves if c.kind == "diagonal"]
    keel_curve = next(c for c in curves if c.kind == "keel")
    wet = keel_zs < -1e-6
    scored = [
        c
        for c in curves
        if c.kind in {"waterline_nurbs", "station", "diagonal", "keel", "u_isocurve", "v_isocurve"}
    ]
    summary = {
        "waterline_max_abs_curvature_1_m": max(c.max_abs_curvature_1_m for c in waterlines),
        "waterline_rms_curvature_1_m": float(
            math.sqrt(sum(c.rms_curvature_1_m ** 2 for c in waterlines) / len(waterlines))
        ),
        "waterline_max_slope_jump": max(c.max_slope_jump for c in waterlines),
        "diagonal_max_abs_curvature_1_m": max(c.max_abs_curvature_1_m for c in diagonal_curves),
        "diagonal_rms_curvature_1_m": float(
            math.sqrt(sum(c.rms_curvature_1_m ** 2 for c in diagonal_curves) / len(diagonal_curves))
        ),
        "keel_max_abs_curvature_1_m": keel_curve.max_abs_curvature_1_m,
        "keel_rms_curvature_1_m": keel_curve.rms_curvature_1_m,
        "keel_flat_run_m": _flat_run_length_m(
            keel_x[wet], keel_zs[wet], float(params.canoe_body_draft_m or 0.557)
        ),
        "station_g1_worst_angle_deg": max(c.g1_worst_angle_deg for c in station_curves),
        "max_sign_changes": max(c.sign_changes for c in scored),
    }
    return {
        "schema": "loftwright.fairness.baseline.v1",
        "source": "main 5e980f4 family loft, unchanged by STEP 0 plumbing",
        "n_stations": n_stations,
        "n_points_per_half_station": n_points,
        "dense_samples": DENSE_SAMPLES,
        "waterline_z_m": list(WATERLINE_Z_M),
        "relative_tolerance": RELATIVE_TOLERANCE,
        "tolerance_notes": (
            "A later hull fails non-regression when a summary metric exceeds "
            f"the baseline by more than {RELATIVE_TOLERANCE:.0%}, or when the "
            "keel flat-run length grows. Absolute floors: "
            f"curvature {ABS_CURVATURE_FLOOR} 1/m, slope jump {ABS_SLOPE_FLOOR}, "
            f"G1 angle {ABS_ANGLE_FLOOR_DEG} deg."
        ),
        "summary": summary,
        "curves": [
            {
                "name": c.name,
                "kind": c.kind,
                "abscissa": list(c.abscissa),
                "ordinate": list(c.ordinate),
                "curvature_1_m": list(c.curvature_1_m),
                "max_abs_curvature_1_m": c.max_abs_curvature_1_m,
                "rms_curvature_1_m": c.rms_curvature_1_m,
                "max_slope_jump": c.max_slope_jump,
                "sign_changes": c.sign_changes,
                "g1_worst_angle_deg": c.g1_worst_angle_deg,
            }
            for c in curves
        ],
    }


def _limit(baseline: float, *, floor: float) -> float:
    return max(float(baseline) * (1.0 + RELATIVE_TOLERANCE), float(baseline) + floor)


def compare_to_baseline(current: dict[str, object], baseline: dict[str, object]) -> list[str]:
    """Return human-readable non-regression failures. Empty means pass."""
    failures: list[str] = []
    now = current["summary"]
    was = baseline["summary"]
    checks = (
        ("waterline_max_abs_curvature_1_m", ABS_CURVATURE_FLOOR),
        ("waterline_rms_curvature_1_m", ABS_CURVATURE_FLOOR),
        ("waterline_max_slope_jump", ABS_SLOPE_FLOOR),
        ("diagonal_max_abs_curvature_1_m", ABS_CURVATURE_FLOOR),
        ("diagonal_rms_curvature_1_m", ABS_CURVATURE_FLOOR),
        ("keel_max_abs_curvature_1_m", ABS_CURVATURE_FLOOR),
        ("keel_rms_curvature_1_m", ABS_CURVATURE_FLOOR),
        ("station_g1_worst_angle_deg", ABS_ANGLE_FLOOR_DEG),
        ("max_sign_changes", 0.0),
        ("keel_flat_run_m", 0.0),
    )
    for key, floor in checks:
        limit = _limit(float(was[key]), floor=floor)
        if key == "max_sign_changes":
            limit = float(was[key]) + max(1.0, RELATIVE_TOLERANCE * float(was[key]))
        if float(now[key]) > limit + 1e-12:
            failures.append(f"{key}: {now[key]} > {limit} (baseline {was[key]})")
    if float(now["keel_flat_run_m"]) > FLAT_RUN_MIN_M and float(now["keel_flat_run_m"]) > float(
        was["keel_flat_run_m"]
    ) + 1e-9:
        failures.append(
            f"keel_flat_run_m: {now['keel_flat_run_m']} exceeds baseline {was['keel_flat_run_m']}"
        )
    return failures
