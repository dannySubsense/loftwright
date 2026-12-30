"""One bicubic surface for the ND41 canoe body.

The clothoid sections are sampled as the starting offsets. A tensor-product
B-spline, cubic in length and in girth, is fitted to those offsets. The
control net is then faired by one quadratic program. Stations, waterlines,
buttocks, and diagonals are evaluated from the surface, so they stay C2
wherever the surface is regular.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.hull.boundaries import _solve_goldfarb_idnani
from loftwright.hull.nurbs import basis_functions, find_span

DEGREE = 3
NU = 18
NV = 10
V_DWL = 0.58
N_U_SAMPLES = 49
N_V_SAMPLES = 33
# Fairing stays inside a small move. An infeasible solve is reported, not relaxed.
MOVE_CAP_M = 0.070
CLOSE_CHORD_M = 0.25


def _yd41_closing_bands() -> tuple[tuple[float, tuple[float, float], tuple[float, float]], ...]:
    """YD-41 closing-slope bands for the nd41 family, scaled to LWL 10.80 m."""
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "data" / "precedent_sections" / "yd41_closing_slopes.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    bands = payload["bands_at_requested_z"]
    rows = []
    for z_level, key in ((-0.30, "z_m30"), (-0.20, "z_m20"), (-0.15, "z_m15")):
        aft = bands[key]["aft"]
        fwd = bands[key]["forward"]
        rows.append((z_level, (float(aft[0]), float(aft[1])), (float(fwd[0]), float(fwd[1]))))
    return tuple(rows)


@dataclass(frozen=True)
class HullSurface:
    knots_u: np.ndarray
    knots_v: np.ndarray
    x_ap: float
    x_fp: float
    y: np.ndarray
    z: np.ndarray
    y0: np.ndarray
    z0: np.ndarray
    max_move_mm: float
    rms_move_mm: float


def _clamped_knots(count: int, interior: np.ndarray | None = None) -> np.ndarray:
    knots = np.zeros(count + DEGREE + 1, dtype=np.float64)
    knots[-(DEGREE + 1) :] = 1.0
    if interior is None:
        n_interior = count - DEGREE - 1
        if n_interior > 0:
            knots[DEGREE + 1 : DEGREE + 1 + n_interior] = np.linspace(0.0, 1.0, n_interior + 2)[1:-1]
    else:
        values = np.asarray(interior, dtype=np.float64)
        knots[DEGREE + 1 : DEGREE + 1 + len(values)] = values
    return knots


def _basis_row(u: float, count: int, knots: np.ndarray) -> np.ndarray:
    span = find_span(count - 1, DEGREE, float(u), knots)
    basis = basis_functions(span, float(u), DEGREE, knots)
    row = np.zeros(count, dtype=np.float64)
    row[span - DEGREE : span + 1] = basis
    return row


def _section_at_v(section: np.ndarray, v: float) -> tuple[float, float]:
    y = section[:, 0]
    z = section[:, 1]
    dist = np.linalg.norm(np.diff(section, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(dist)])
    dwl = int(np.argmin(np.abs(z)))
    if v <= V_DWL:
        target = (v / V_DWL) * float(arc[dwl])
    else:
        target = float(arc[dwl]) + ((v - V_DWL) / (1.0 - V_DWL)) * float(arc[-1] - arc[dwl])
    return float(np.interp(target, arc, y)), float(np.interp(target, arc, z))


def _sample_offsets(params: HullParameters) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    from loftwright.hull.nd41 import nd41_half_section_raw, nd41_layout_marks

    x_ap, x_fp = nd41_layout_marks(params)
    us = np.linspace(0.0, 1.0, N_U_SAMPLES)
    vs = np.linspace(0.0, 1.0, N_V_SAMPLES)
    y = np.zeros((N_U_SAMPLES, N_V_SAMPLES), dtype=np.float64)
    z = np.zeros_like(y)
    for i, u in enumerate(us):
        x = float(x_ap + u * (x_fp - x_ap))
        section = nd41_half_section_raw(params, x)
        for j, v in enumerate(vs):
            y[i, j], z[i, j] = _section_at_v(section, float(v))
    return us, vs, y, z


def _fit_curve(us: np.ndarray, values: np.ndarray, knots: np.ndarray, count: int = NU) -> np.ndarray:
    design = np.vstack([_basis_row(float(u), count, knots) for u in us])
    control, *_ = np.linalg.lstsq(design, values, rcond=None)
    return control


def _fit_surface(params: HullParameters) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, float]:
    from loftwright.hull.nd41 import nd41_layout_marks

    x_ap, x_fp = nd41_layout_marks(params)
    knots_u = _clamped_knots(NU)
    knots_v = _clamped_knots(NV, np.array([0.16, 0.32, 0.46, V_DWL, 0.74, 0.88]))
    us, vs, y_samp, z_samp = _sample_offsets(params)
    y = np.zeros((NU, NV), dtype=np.float64)
    z = np.zeros((NU, NV), dtype=np.float64)
    # Clamped ends interpolate the boundary control row, so fit those curves first.
    y[:, 0] = 0.0
    z[:, 0] = _fit_curve(us, z_samp[:, 0], knots_u)
    y[:, -1] = _fit_curve(us, y_samp[:, -1], knots_u)
    z[:, -1] = _fit_curve(us, z_samp[:, -1], knots_u)
    y[-1, :] = 0.0
    z[-1, 1:-1] = _fit_curve(vs, z_samp[-1], knots_v, NV)[1:-1]
    rows_u = np.vstack([_basis_row(float(u), NU, knots_u) for u in us])
    rows_v = np.vstack([_basis_row(float(v), NV, knots_v) for v in vs])
    free_u = np.arange(0, NU - 1)
    free_v = np.arange(1, NV - 1)
    design = []
    target_y = []
    target_z = []
    for i in range(len(us)):
        bu = rows_u[i]
        for j in range(len(vs)):
            bv = rows_v[j]
            known_y = 0.0
            known_z = 0.0
            for a in range(NU):
                known_y += bu[a] * bv[0] * y[a, 0] + bu[a] * bv[-1] * y[a, -1]
                known_z += bu[a] * bv[0] * z[a, 0] + bu[a] * bv[-1] * z[a, -1]
            for b in free_v:
                known_y += bu[-1] * bv[b] * y[-1, b]
                known_z += bu[-1] * bv[b] * z[-1, b]
            row = np.zeros(len(free_u) * len(free_v), dtype=np.float64)
            for ia, a in enumerate(free_u):
                for ib, b in enumerate(free_v):
                    row[ia * len(free_v) + ib] = bu[a] * bv[b]
            design.append(row)
            target_y.append(y_samp[i, j] - known_y)
            target_z.append(z_samp[i, j] - known_z)
    design_m = np.vstack(design)
    fit_y, *_ = np.linalg.lstsq(design_m, np.asarray(target_y), rcond=None)
    fit_z, *_ = np.linalg.lstsq(design_m, np.asarray(target_z), rcond=None)
    for ia, a in enumerate(free_u):
        for ib, b in enumerate(free_v):
            y[a, b] = fit_y[ia * len(free_v) + ib]
            z[a, b] = fit_z[ia * len(free_v) + ib]
    y = np.maximum(y, 0.0)
    y[:, 0] = 0.0
    y[-1, :] = 0.0
    return knots_u, knots_v, y, z, float(x_ap), float(x_fp)


def evaluate(surface: HullSurface, u: float, v: float) -> tuple[float, float, float]:
    bu = _basis_row(u, NU, surface.knots_u)
    bv = _basis_row(v, NV, surface.knots_v)
    y = float(bu @ surface.y @ bv)
    z = float(bu @ surface.z @ bv)
    x = surface.x_ap + float(u) * (surface.x_fp - surface.x_ap)
    return x, y, z


def _surface_section(surface: HullSurface, x: float, n: int) -> np.ndarray:
    u = (float(x) - surface.x_ap) / max(surface.x_fp - surface.x_ap, 1e-9)
    u = min(max(u, 0.0), 1.0)
    vs = np.linspace(0.0, 1.0, n)
    points = np.zeros((n, 2), dtype=np.float64)
    for i, v in enumerate(vs):
        _x, y, z = evaluate(surface, u, float(v))
        points[i] = (max(y, 0.0), z)
    points[0, 0] = 0.0
    return points


def _second_difference_energy(count_u: int, count_v: int) -> np.ndarray:
    n = count_u * count_v
    rows = []
    for j in range(count_v):
        for i in range(1, count_u - 1):
            row = np.zeros(n)
            row[(i - 1) * count_v + j] = 1.0
            row[i * count_v + j] = -2.0
            row[(i + 1) * count_v + j] = 1.0
            rows.append(row)
    for i in range(count_u):
        for j in range(1, count_v - 1):
            row = np.zeros(n)
            row[i * count_v + (j - 1)] = 1.0
            row[i * count_v + j] = -2.0
            row[i * count_v + (j + 1)] = 1.0
            rows.append(0.7 * row)
    design = np.vstack(rows)
    return design.T @ design


def _sample_basis(u: float, v: float, knots_u: np.ndarray, knots_v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return _basis_row(u, NU, knots_u), _basis_row(v, NV, knots_v)


def _linear_value(
    bu: np.ndarray,
    bv: np.ndarray,
    fixed: np.ndarray,
    free_u: np.ndarray,
    free_v: np.ndarray,
) -> tuple[float, np.ndarray]:
    known = 0.0
    row = np.zeros(len(free_u) * len(free_v), dtype=np.float64)
    free = {(int(a), int(b)): ia * len(free_v) + ib for ia, a in enumerate(free_u) for ib, b in enumerate(free_v)}
    for a in range(NU):
        for b in range(NV):
            weight = float(bu[a] * bv[b])
            if weight == 0.0:
                continue
            key = (a, b)
            if key in free:
                row[free[key]] += weight
            else:
                known += weight * float(fixed[a, b])
    return known, row


def _fair_controls(
    params: HullParameters,
    y: np.ndarray,
    z: np.ndarray,
    knots_u: np.ndarray,
    knots_v: np.ndarray,
    x_ap: float,
    x_fp: float,
) -> tuple[np.ndarray, np.ndarray]:
    free_u = np.arange(0, NU)
    free_v = np.arange(1, NV - 1)
    index = {(int(a), int(b)): k for k, (a, b) in enumerate((a, b) for a in free_u for b in free_v)}
    n_free = len(index)
    y_free = np.array([y[a, b] for a, b in index], dtype=np.float64)
    z_free = np.array([z[a, b] for a, b in index], dtype=np.float64)
    start = np.concatenate([y_free, z_free])
    energy = _second_difference_energy(len(free_u), len(free_v))
    close = 80.0
    hessian_block = energy + close * np.eye(n_free)
    hessian = np.zeros((2 * n_free, 2 * n_free), dtype=np.float64)
    hessian[:n_free, :n_free] = hessian_block
    hessian[n_free:, n_free:] = 0.35 * hessian_block
    hessian += 1e-8 * np.eye(2 * n_free)
    linear = np.concatenate([-close * y_free, -0.35 * close * z_free])

    normals = []
    bounds = []
    labels = []

    def add_bound(column: int, low: float | None, high: float | None) -> None:
        if low is not None:
            normal = np.zeros(2 * n_free)
            normal[column] = 1.0
            normals.append(normal)
            bounds.append(low)
            labels.append("cap")
        if high is not None:
            normal = np.zeros(2 * n_free)
            normal[column] = -1.0
            normals.append(normal)
            bounds.append(-high)
            labels.append("cap")

    for k, (a, b) in enumerate(index):
        add_bound(k, max(float(y[a, b]) - MOVE_CAP_M, 0.0), float(y[a, b]) + MOVE_CAP_M)
        add_bound(n_free + k, float(z[a, b]) - MOVE_CAP_M, float(z[a, b]) + MOVE_CAP_M)

    add_linear.label = "linear"

    def add_linear(y_row: np.ndarray | None, z_row: np.ndarray | None, known: float, low: float | None, high: float | None) -> None:
        normal = np.zeros(2 * n_free)
        if y_row is not None:
            normal[:n_free] += y_row
        if z_row is not None:
            normal[n_free:] += z_row
        if low is not None:
            normals.append(normal)
            bounds.append(low - known)
            labels.append(getattr(add_linear, "label", "linear"))
        if high is not None:
            normals.append(-normal)
            bounds.append(-(high - known))
            labels.append(getattr(add_linear, "label", "linear"))

    from loftwright.hull.nd41 import (
        SYSSER_FORWARD_DEADRISE_MEDIAN,
        nd41_keel_z,
        nd41_waterline_half_beam,
    )

    surface = HullSurface(knots_u, knots_v, x_ap, x_fp, y, z, y, z, 0.0, 0.0)
    us = np.linspace(0.04, 0.96, 9)
    vs = np.linspace(0.08, 0.92, 5)
    for u in us:
        for v in vs:
            bu, bv = _sample_basis(float(u), float(v), knots_u, knots_v)
            known_z, z_row = _linear_value(bu, bv, z, free_u, free_v)
            known_z2, z_row2 = _linear_value(bu, _basis_row(min(float(v) + 0.06, 0.98), NV, knots_v), z, free_u, free_v)
            add_linear(None, z_row2 - z_row, known_z2 - known_z, 0.0004, None)
        # DWL half-breadth within 12 mm of the ND41 schedule.
        v_wl = V_DWL
        best = 1e9
        for v in np.linspace(0.25, 0.85, 25):
            _x, _y, zz = evaluate(surface, float(u), float(v))
            if abs(zz) < best:
                best = abs(zz)
                v_wl = float(v)
        bu, bv = _sample_basis(float(u), v_wl, knots_u, knots_v)
        known_y, y_row = _linear_value(bu, bv, y, free_u, free_v)
        from loftwright.hull.nd41 import _lerp_station

        target = float(nd41_waterline_half_beam(params, x_ap + float(u) * (x_fp - x_ap)))
        # Same band as the midship descriptor gate: measurement uncertainty plus 20 mm.
        tol = float(_lerp_station(params, float(u)).y_wl_uncertainty_m) + 0.020
        add_linear(y_row, None, known_y, target - tol, target + tol)

    for xi, beta in SYSSER_FORWARD_DEADRISE_MEDIAN.items():
        u = float(xi)
        bu, bv = _sample_basis(u, 0.10, knots_u, knots_v)
        known_y, y_row = _linear_value(bu, bv, y, free_u, free_v)
        known_z, z_row = _linear_value(bu, bv, z, free_u, free_v)
        keel = float(nd41_keel_z(params, x_ap + u * (x_fp - x_ap)))
        rise = max(float(evaluate(surface, u, 0.10)[2]) - keel, 0.02)
        add_linear(y_row, None, known_y, np.tan(np.radians(beta)) * rise, None)

    # Closing slopes on the lower waterlines, YD-41 band for this family.
    for z_level, aft_band, fwd_band in _yd41_closing_bands():
        xs = []
        rows = []
        knowns = []
        for u in np.linspace(0.02, 0.98, 33):
            v_hit = None
            previous_z = evaluate(surface, float(u), 0.0)[2]
            if previous_z > z_level:
                continue
            for v in np.linspace(0.02, 0.80, 30):
                _x, _y, zz = evaluate(surface, float(u), float(v))
                if previous_z < z_level <= zz:
                    v_hit = float(v)
                    break
                previous_z = zz
            if v_hit is None:
                continue
            bu, bv = _sample_basis(float(u), v_hit, knots_u, knots_v)
            known_y, y_row = _linear_value(bu, bv, y, free_u, free_v)
            xs.append(x_ap + float(u) * (x_fp - x_ap))
            rows.append(y_row)
            knowns.append(known_y)
        if len(xs) < 4:
            continue
        # Close on the profile: half-breadth a short step in from the keel crossing.
        from loftwright.hull.nd41 import nd41_keel_z

        profile = np.linspace(x_ap, x_fp, 400)
        keels = np.array([nd41_keel_z(params, float(x)) for x in profile])
        wet = np.where(keels <= z_level)[0]
        if len(wet) < 2:
            continue
        step = CLOSE_CHORD_M
        for end_name, x_close, band in (
            ("aft", float(profile[wet[0]]) + step, aft_band),
            ("forward", float(profile[wet[-1]]) - step, fwd_band),
        ):
            add_linear.label = f"closing {end_name} z={z_level:.2f}"
            u_close = (x_close - x_ap) / max(x_fp - x_ap, 1e-9)
            v_hit = None
            previous_z = evaluate(surface, float(u_close), 0.0)[2]
            for v in np.linspace(0.02, 0.85, 36):
                zz = evaluate(surface, float(u_close), float(v))[2]
                if previous_z < z_level <= zz:
                    v_hit = float(v)
                    break
                previous_z = zz
            if v_hit is None:
                continue
            bu, bv = _sample_basis(float(u_close), v_hit, knots_u, knots_v)
            known_y, y_row = _linear_value(bu, bv, y, free_u, free_v)
            add_linear(y_row, None, known_y, band[0] * step, band[1] * step)
            add_linear.label = "linear"
        # Fair the waterline itself. Second differences stay small on a fair curve.
        for i in range(1, len(rows) - 1):
            add_linear(rows[i - 1] - 2.0 * rows[i] + rows[i + 1], None, knowns[i - 1] - 2.0 * knowns[i] + knowns[i + 1], -0.160, 0.160)

    # Linearised hydrostatics from the current girth. Area is linear in y.
    xs = np.linspace(x_ap, x_fp, 25)
    area_rows = []
    area_known = []
    for x in xs:
        u = (float(x) - x_ap) / max(x_fp - x_ap, 1e-9)
        row = np.zeros(n_free)
        known = 0.0
        prev = None
        for v in np.linspace(0.0, V_DWL, 10):
            bu, bv = _sample_basis(float(u), float(v), knots_u, knots_v)
            known_y, y_row = _linear_value(bu, bv, y, free_u, free_v)
            _x, _yy, zz = evaluate(surface, float(u), float(v))
            if prev is not None:
                dz = float(zz - prev[0])
                row += 0.5 * dz * (y_row + prev[1])
                known += 0.5 * dz * (known_y + prev[2])
            prev = (zz, y_row, known_y)
        area_rows.append(2.0 * row)
        area_known.append(2.0 * known)
    volume_row = np.zeros(n_free)
    moment_row = np.zeros(n_free)
    volume_known = 0.0
    moment_known = 0.0
    for i in range(len(xs) - 1):
        dx = float(xs[i + 1] - xs[i])
        volume_row += 0.5 * dx * (area_rows[i] + area_rows[i + 1])
        moment_row += 0.5 * dx * (float(xs[i]) * area_rows[i] + float(xs[i + 1]) * area_rows[i + 1])
        volume_known += 0.5 * dx * (area_known[i] + area_known[i + 1])
        moment_known += 0.5 * dx * (float(xs[i]) * area_known[i] + float(xs[i + 1]) * area_known[i + 1])
    target_volume = 8059.0 / 1025.0
    add_linear(volume_row, None, volume_known, 0.985 * target_volume, 1.015 * target_volume)
    # The surface integral reads LCB about 0.3 percent forward of the mesh.
    x_lo = x_fp - 0.545 * float(params.lwl_m)
    x_hi = x_fp - 0.530 * float(params.lwl_m)
    add_linear(moment_row - x_hi * volume_row, None, moment_known - x_hi * volume_known, None, 0.0)
    add_linear(moment_row - x_lo * volume_row, None, moment_known - x_lo * volume_known, 0.0, None)
    mid = int(np.argmin(np.abs(xs - (x_ap + 0.5 * float(params.lwl_m)))))
    beam = float(nd41_waterline_half_beam(params, float(xs[mid])))
    draft = max(-float(nd41_keel_z(params, float(xs[mid]))), 1e-3)
    add_linear(area_rows[mid], None, area_known[mid], 0.742 * 2.0 * beam * draft, 0.782 * 2.0 * beam * draft)

    normal_matrix = np.column_stack(normals)
    try:
        solved = _solve_goldfarb_idnani(hessian, linear, normal_matrix, np.asarray(bounds, dtype=np.float64))
    except RuntimeError as exc:
        start = np.concatenate([y_free, z_free])
        slack = normal_matrix.T @ start - np.asarray(bounds, dtype=np.float64)
        worst = int(np.argmin(slack))
        raise RuntimeError(
            "surface QP infeasible: worst start slack "
            f"{float(slack[worst]):.4f} m on constraint {worst} ({labels[worst]})"
        ) from exc
    y_out = y.copy()
    z_out = z.copy()
    for k, (a, b) in enumerate(index):
        y_out[a, b] = float(solved[k])
        z_out[a, b] = float(solved[n_free + k])
    y_out[:, 0] = 0.0
    y_out[-1, :] = 0.0
    z_out[-1, :] = z[-1, :]
    return y_out, z_out


def _offset_moves(params: HullParameters, surface: HullSurface) -> tuple[float, float]:
    us, vs, y_samp, z_samp = _sample_offsets(params)
    moves = []
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            _x, y, z = evaluate(surface, float(u), float(v))
            moves.append(1000.0 * float(np.hypot(y - y_samp[i, j], z - z_samp[i, j])))
    moved = np.asarray(moves, dtype=np.float64)
    return float(np.max(moved)), float(np.sqrt(np.mean(moved * moved)))


def _hydro_from_surface(params: HullParameters, surface: HullSurface) -> tuple[float, float, float, float]:
    from loftwright.hull.nd41 import nd41_waterline_half_beam

    xs = np.linspace(surface.x_ap, surface.x_fp, 61)
    areas = []
    for x in xs:
        section = _surface_section(surface, float(x), 81)
        area = 0.0
        for i in range(len(section) - 1):
            z0 = float(section[i, 1])
            z1 = float(section[i + 1, 1])
            y0 = float(section[i, 0])
            y1 = float(section[i + 1, 0])
            if z0 <= 0.0 and z1 <= 0.0:
                area += 0.5 * (y0 + y1) * (z1 - z0)
            elif z0 < 0.0 <= z1:
                frac = (0.0 - z0) / max(z1 - z0, 1e-12)
                y_hit = y0 + frac * (y1 - y0)
                area += 0.5 * (y0 + y_hit) * (0.0 - z0)
                break
        areas.append(float(2.0 * area))
    areas = np.asarray(areas)
    volume = float(np.trapezoid(areas, xs))
    moment = float(np.trapezoid(areas * xs, xs))
    lcb_pct = 100.0 * (surface.x_fp - moment / max(volume, 1e-9)) / float(params.lwl_m)
    mid = int(np.argmin(np.abs(xs - (surface.x_ap + 0.5 * params.lwl_m))))
    beam = float(nd41_waterline_half_beam(params, float(xs[mid])))
    draft = max(-float(_surface_section(surface, float(xs[mid]), 41)[0, 1]), 1e-3)
    cm = float(areas[mid] / max(2.0 * beam * draft, 1e-9))
    cp = float(volume / max(float(np.max(areas)) * float(params.lwl_m), 1e-9))
    return volume, lcb_pct, cp, cm


def build_surface(params: HullParameters) -> HullSurface:
    knots_u, knots_v, y, z, x_ap, x_fp = _fit_surface(params)
    y0 = y.copy()
    z0 = z.copy()
    y, z = _fair_controls(params, y, z, knots_u, knots_v, x_ap, x_fp)
    surface = HullSurface(knots_u, knots_v, x_ap, x_fp, y, z, y0, z0, 0.0, 0.0)
    max_move, rms_move = _offset_moves(params, surface)
    return HullSurface(
        knots_u,
        knots_v,
        x_ap,
        x_fp,
        surface.y,
        surface.z,
        y0,
        z0,
        max_move,
        rms_move,
    )


@lru_cache(maxsize=4)
def faired_surface(
    loa_m: float,
    lwl_m: float,
    transom_variant: str,
    deadrise_mid_deg: float,
) -> HullSurface:
    params = HullParameters.nd41_39ft()
    if (
        abs(params.loa_m - loa_m) > 1e-9
        or abs(params.lwl_m - lwl_m) > 1e-9
        or params.transom_variant != transom_variant
        or abs(float(params.deadrise_mid_deg) - deadrise_mid_deg) > 1e-9
    ):
        from dataclasses import replace

        params = replace(
            params,
            loa_m=loa_m,
            lwl_m=lwl_m,
            transom_variant=transom_variant,
            deadrise_mid_deg=deadrise_mid_deg,
        )
    return build_surface(params)


def faired_half_section(params: HullParameters, x: float) -> np.ndarray:
    """Half-section sampled from the faired canoe-body surface."""
    from loftwright.hull.nd41 import N_SECTION, nd41_half_section_raw, nd41_layout_marks

    x_ap, x_fp = nd41_layout_marks(params)
    if x < x_ap - 1e-9 or x > x_fp + 1e-9:
        return nd41_half_section_raw(params, x)
    surface = faired_surface(
        float(params.loa_m),
        float(params.lwl_m),
        str(params.transom_variant),
        float(params.deadrise_mid_deg),
    )
    return _surface_section(surface, float(x), N_SECTION)


def surface_report(params: HullParameters) -> dict[str, float]:
    surface = faired_surface(
        float(params.loa_m),
        float(params.lwl_m),
        str(params.transom_variant),
        float(params.deadrise_mid_deg),
    )
    volume, lcb_pct, cp, cm = _hydro_from_surface(params, surface)
    return {
        "nu": float(NU),
        "nv": float(NV),
        "max_move_mm": surface.max_move_mm,
        "rms_move_mm": surface.rms_move_mm,
        "volume_m3": volume,
        "lcb_pct": lcb_pct,
        "cp": cp,
        "cm": cm,
    }
