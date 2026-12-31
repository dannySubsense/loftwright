"""Local bow rebuild that closes the waterlines on the centreline.

The hull aft of the blend station stays the main 570df1a surface. Only the
control points whose support lies entirely forward of that station are
refitted, so the aft surface is unchanged. The stem profile, rake, and
forefoot stay on the design centreline.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
import rhino3dm as rhino

from loftwright.domain.hull import HullParameters
from loftwright.hull.nurbs import (
    DEGREE,
    _full_knots_from_surface,
    basis_functions,
    control_net_from_surface,
    evaluate_surface,
    find_span,
    interpolate_surface,
    interpolate_surface_monotone_u,
    surface_from_control_net,
)
from loftwright.hull.parametric import hull_layout, keel_z, sheer_z

# The measured hook on main 570df1a sits at x >= 10.90 m. The blend is the
# aft-most station at or aft of 0.40 m behind the FP, inside the 0.3-0.5 m
# window and aft of every measured hook.
BLEND_AFT_OF_FP_M = 0.40
NOSE_FLOOR_M = 0.0005
_BAND_PATH = Path(__file__).resolve().parents[3] / "data" / "precedent_sections" / "dsyhs_stem_entry.json"


@lru_cache(maxsize=1)
def stem_entry_bands() -> dict[str, object]:
    return json.loads(_BAND_PATH.read_text(encoding="utf-8"))


def blend_station_index(xs: np.ndarray, x_fp: float) -> int:
    """Return the blend station: aft-most station at or aft of FP - 0.40 m."""
    limit = float(x_fp) - BLEND_AFT_OF_FP_M
    hits = np.flatnonzero(np.asarray(xs, dtype=np.float64) <= limit + 1e-9)
    if len(hits) == 0:
        raise RuntimeError("no station lies aft of the bow blend")
    index = int(hits[-1])
    if index < 3 or index >= len(xs) - 3:
        raise RuntimeError("bow blend station leaves too few stations on one side")
    return index


def stem_x_at_z(params: HullParameters, z: float) -> float:
    """Centreline x where the design profile reaches height ``z``."""
    layout = hull_layout(params)
    if z <= 1e-9:
        return float(layout.x_fp)
    lo = float(layout.x_fp)
    hi = float(params.loa_m)
    if keel_z(params, hi) < z - 1e-9:
        return hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if keel_z(params, mid) < z:
            lo = mid
        else:
            hi = mid
    return hi


def _band_for_z(z: float, sheer: float) -> tuple[float, float, float]:
    """Return (entry_deg, band_lo, band_hi) for the 100 mm chord at height z."""
    bands = stem_entry_bands()["bands"]
    if z >= sheer - 0.02:
        row = bands["sheer"]
    else:
        keys = [-0.1, 0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2]
        nearest = min(keys, key=lambda item: abs(item - z))
        row = bands[f"{nearest:.1f}"]
        if row["half_entry_100mm_deg"] is None:
            row = bands["sheer"]
    lo, hi = row["half_entry_100mm_deg"]
    return 0.5 * (float(lo) + float(hi)), float(lo), float(hi)


def _hermite(x: float, x0: float, x1: float, y0: float, m0: float, y1: float, m1: float) -> float:
    span = x1 - x0
    if span <= 1e-9:
        return y1
    t = min(max((x - x0) / span, 0.0), 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * y0 + h10 * span * m0 + h01 * y1 + h11 * span * m1


def _waterline_on_surface(surface: rhino.NurbsSurface, z: float, n_u: int = 240, n_v: int = 48) -> tuple[np.ndarray, np.ndarray]:
    xs: list[float] = []
    ys: list[float] = []
    for u in np.linspace(0.0, 1.0, n_u):
        curve = np.vstack([evaluate_surface(surface, float(u), float(v)) for v in np.linspace(0.0, 1.0, n_v)])
        hit = _y_at_z(curve[:, 1], curve[:, 2], z)
        if hit is None:
            continue
        x = float(curve[int(np.argmin(np.abs(curve[:, 2] - z))), 0])
        if xs and x <= xs[-1] + 1e-6:
            continue
        xs.append(x)
        ys.append(hit)
    return np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)


def _y_at_z(ys: np.ndarray, zs: np.ndarray, z: float) -> float | None:
    hits: list[float] = []
    for i in range(len(zs) - 1):
        z0 = float(zs[i])
        z1 = float(zs[i + 1])
        if abs(z0 - z) <= 1e-8:
            hits.append(float(ys[i]))
        elif (z0 - z) * (z1 - z) < 0.0:
            t = (z - z0) / (z1 - z0)
            hits.append(float(ys[i] + t * (ys[i + 1] - ys[i])))
    if abs(float(zs[-1]) - z) <= 1e-8:
        hits.append(float(ys[-1]))
    return max(hits) if hits else None


def _slope_at(xs: np.ndarray, ys: np.ndarray, x: float) -> float:
    if len(xs) < 3:
        return 0.0
    index = int(np.searchsorted(xs, x))
    index = min(max(index, 1), len(xs) - 2)
    dx = float(xs[index + 1] - xs[index - 1])
    if abs(dx) < 1e-9:
        return 0.0
    return float(ys[index + 1] - ys[index - 1]) / dx


class _BowPlan:
    def __init__(self, params: HullParameters, surface: rhino.NurbsSurface, x_blend: float):
        self.params = params
        self.x_blend = float(x_blend)
        self.sheer = float(sheer_z(params, params.loa_m))
        self.curves: dict[float, tuple[float, float, float, float, float]] = {}
        heights = [-0.10, 0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, self.sheer]
        keel_blend = float(keel_z(params, self.x_blend))
        for z in heights:
            if z < keel_blend - 1e-6 or z > self.sheer + 1e-6:
                continue
            xs, ys = _waterline_on_surface(surface, float(z))
            if len(xs) < 4:
                continue
            y0 = float(np.interp(self.x_blend, xs, ys))
            m0 = _slope_at(xs, ys, self.x_blend)
            x_stem = stem_x_at_z(params, float(z))
            entry, _lo, _hi = _band_for_z(float(z), self.sheer)
            m1 = -math.tan(math.radians(entry))
            self.curves[float(z)] = (y0, m0, x_stem, m1, entry)

    def half_breadth(self, x: float, z: float) -> float:
        if not self.curves:
            return 0.0
        heights = np.array(sorted(self.curves), dtype=np.float64)
        z_use = float(np.clip(z, heights[0], heights[-1]))
        values = [self._at_height(float(h), x) for h in heights]
        y = float(np.interp(z_use, heights, values))
        return max(y, 0.0)

    def _at_height(self, z: float, x: float) -> float:
        y0, m0, x_stem, m1, _entry = self.curves[z]
        if x <= self.x_blend:
            return y0
        if x >= x_stem - 1e-9:
            return 0.0
        y = _hermite(x, self.x_blend, x_stem, y0, m0, 0.0, m1)
        # A Hermite that leaves the half-space is replaced by a closing power
        # curve with the same end points. The entry gate is checked on the surface.
        if y < 0.0:
            span = max(x_stem - self.x_blend, 1e-9)
            t = (x - self.x_blend) / span
            y = y0 * (1.0 - t) ** 1.4
        return max(y, 0.0)


def rebuild_bow_grids(
    params: HullParameters,
    grids: dict[str, np.ndarray],
    surface: rhino.NurbsSurface,
    xs: np.ndarray,
) -> tuple[dict[str, np.ndarray], int]:
    """Return station grids with the bow closed and the aft stations unchanged."""
    layout = hull_layout(params)
    blend = blend_station_index(xs, layout.x_fp)
    plan = _BowPlan(params, surface, float(xs[blend]))
    port = np.array(grids["port"], dtype=np.float64, copy=True)
    n_points = port.shape[1]
    for i in range(blend + 1, len(xs)):
        x = float(xs[i])
        z_k = float(keel_z(params, x))
        z_s = float(sheer_z(params, x))
        # Keep the main station heights so the section girth stays comparable.
        zs = np.array(port[i, :, 2], dtype=np.float64)
        zs[0] = z_k
        zs[-1] = z_s
        ys = np.array([plan.half_breadth(x, float(z)) for z in zs], dtype=np.float64)
        ys[0] = 0.0
        if x >= params.loa_m - 1e-9:
            ys[:] = 0.0
            zs[:] = z_s
        for j in range(1, n_points):
            ys[j] = max(float(ys[j]), float(ys[j - 1]))
            zs[j] = max(float(zs[j]), float(zs[j - 1]))
        if float(np.min(ys)) < -1e-12:
            raise RuntimeError(f"bow station x={x:.3f} crossed the centreplane")
        port[i, :, 0] = x
        port[i, :, 1] = ys
        port[i, :, 2] = zs
        port[i, 0, 1] = 0.0
        port[i, 0, 2] = z_k if x < params.loa_m - 1e-9 else z_s
    starboard = port.copy()
    starboard[:, :, 1] *= -1.0
    deck = np.array(grids["deck"], dtype=np.float64, copy=True)
    n_deck = deck.shape[1]
    for i in range(blend + 1, len(xs)):
        y_deck = float(port[i, -1, 1])
        z_deck = float(port[i, -1, 2])
        ys = np.linspace(y_deck, -y_deck, n_deck)
        deck[i, :, 0] = float(xs[i])
        deck[i, :, 1] = ys
        deck[i, :, 2] = z_deck
        crown = 0.0 if i == len(xs) - 1 else 0.035 * max(y_deck, 0.0)
        for j, y in enumerate(ys):
            if y_deck > 1e-12:
                deck[i, j, 2] = z_deck + crown * (1.0 - (y / y_deck) ** 2)
    rebuilt = dict(grids)
    rebuilt["port"] = port
    rebuilt["starboard"] = starboard
    rebuilt["deck"] = deck
    rebuilt["outline"] = np.vstack([port[0, ::-1], starboard[0, 1:]])
    return rebuilt, blend


def _basis_row(n_ctrl: int, u: float, knots: np.ndarray) -> np.ndarray:
    span = find_span(n_ctrl - 1, DEGREE, float(u), knots)
    basis = basis_functions(span, float(u), DEGREE, knots)
    row = np.zeros(n_ctrl, dtype=np.float64)
    row[span - DEGREE : span + 1] = basis
    return row


def _support_start(index: int, knots: np.ndarray) -> float:
    return float(knots[index])


def refit_forward_controls(
    surface: rhino.NurbsSurface,
    target: rhino.NurbsSurface,
    u_blend: float,
    *,
    freeze_columns: tuple[int, ...] = (0,),
) -> rhino.NurbsSurface:
    """Refit controls whose support starts forward of ``u_blend``.

    Controls that influence any point at or aft of the blend stay fixed, so
    the surface aft of the blend evaluates exactly as before.
    """
    controls = control_net_from_surface(surface)
    nu, nv, _ = controls.shape
    knots_u = _full_knots_from_surface(surface, 0)
    knots_v = _full_knots_from_surface(surface, 1)
    domain_u = surface.Domain(0)
    domain_v = surface.Domain(1)
    free = [
        i
        for i in range(nu)
        if _support_start(i, knots_u) > float(domain_u.T0 + u_blend * (domain_u.T1 - domain_u.T0)) + 1e-9
    ]
    if len(free) < 2:
        raise RuntimeError("bow refit has no free longitudinal controls")
    frozen = [i for i in range(nu) if i not in free]
    samples_u = np.linspace(min(u_blend + 0.01, 0.98), 1.0, 28)
    samples_v = np.linspace(0.0, 1.0, nv)
    rows = []
    targets = []
    for u in samples_u:
        bu = _basis_row(nu, float(domain_u.T0 + u * (domain_u.T1 - domain_u.T0)), knots_u)
        for v in samples_v:
            bv = _basis_row(nv, float(domain_v.T0 + float(v) * (domain_v.T1 - domain_v.T0)), knots_v)
            weight = np.outer(bu, bv).reshape(-1)
            known = np.zeros(3, dtype=np.float64)
            for i in frozen:
                for j in range(nv):
                    known += weight[i * nv + j] * controls[i, j]
            free_weight = []
            for i in free:
                for j in range(nv):
                    if j in freeze_columns:
                        known += weight[i * nv + j] * controls[i, j]
                        free_weight.append(0.0)
                    else:
                        free_weight.append(weight[i * nv + j])
            rows.append(free_weight)
            targets.append(evaluate_surface(target, float(u), float(v)) - known)
    matrix = np.asarray(rows, dtype=np.float64)
    rhs = np.asarray(targets, dtype=np.float64)
    # Drop the frozen-column placeholders, which are identically zero.
    keep = np.flatnonzero(np.max(np.abs(matrix), axis=0) > 0.0)
    solution, *_ = np.linalg.lstsq(matrix[:, keep], rhs, rcond=None)
    fitted = controls.copy()
    cursor = 0
    free_slots = []
    for i in free:
        for j in range(nv):
            if j in freeze_columns:
                continue
            free_slots.append((i, j))
    for slot, column in enumerate(keep):
        i, j = free_slots[int(column)]
        fitted[i, j] = solution[slot]
        cursor += 1
    del cursor
    # Port half-space. A fitted control that crosses the centreplane is
    # projected back; the gate then measures the resulting surface.
    fitted[:, :, 1] = np.maximum(fitted[:, :, 1], 0.0)
    for j in freeze_columns:
        fitted[:, j, :] = controls[:, j, :]
    return surface_from_control_net(surface, fitted)


def _bow_target_surface(grid: np.ndarray, *, monotone: bool) -> rhino.NurbsSurface:
    if monotone:
        controls, u_knots, v_knots, _, _ = interpolate_surface_monotone_u(grid)
    else:
        controls, u_knots, v_knots, _, _ = interpolate_surface(grid)
    from loftwright.hull.nurbs import _nurbs_surface_from_controls

    return _nurbs_surface_from_controls(controls, u_knots, v_knots)


def apply_local_bow_rebuild(
    params: HullParameters,
    grids: dict[str, np.ndarray],
    surfaces: dict[str, rhino.NurbsSurface],
    xs: np.ndarray,
) -> tuple[dict[str, np.ndarray], dict[str, rhino.NurbsSurface], int]:
    """Close the bow and keep the surface aft of the blend bit-identical."""
    rebuilt, blend = rebuild_bow_grids(params, grids, surfaces["port"], xs)
    _, _, _, u_params, _ = interpolate_surface_monotone_u(grids["port"])
    u_blend = float(u_params[blend])
    bow_port = rebuilt["port"][blend:]
    bow_starboard = rebuilt["starboard"][blend:]
    bow_deck = rebuilt["deck"][blend:]
    target_port = _bow_target_surface(bow_port, monotone=True)
    target_starboard = _bow_target_surface(bow_starboard, monotone=True)
    target_deck = _bow_target_surface(bow_deck, monotone=False)
    # The bow target is parameterized on the bow span. Map its samples onto
    # the full-hull parameter by station fraction forward of the blend.
    port = _refit_to_bow_target(surfaces["port"], target_port, u_blend, rebuilt["port"], blend, sign=1.0)
    starboard = _refit_to_bow_target(
        surfaces["starboard"], target_starboard, u_blend, rebuilt["starboard"], blend, sign=-1.0
    )
    deck = _refit_deck(surfaces["deck"], target_deck, u_blend, rebuilt["deck"], blend)
    out = dict(surfaces)
    out["port"] = port
    out["starboard"] = starboard
    out["deck"] = deck
    _require_half_space(port, starboard)
    return rebuilt, out, blend


def _refit_to_bow_target(
    surface: rhino.NurbsSurface,
    target: rhino.NurbsSurface,
    u_blend: float,
    grid: np.ndarray,
    blend: int,
    *,
    sign: float,
) -> rhino.NurbsSurface:
    del grid, blend
    controls = control_net_from_surface(surface)
    nu, nv, _ = controls.shape
    knots_u = _full_knots_from_surface(surface, 0)
    knots_v = _full_knots_from_surface(surface, 1)
    domain_u = surface.Domain(0)
    domain_v = surface.Domain(1)
    u_blend_abs = float(domain_u.T0 + u_blend * (domain_u.T1 - domain_u.T0))
    free = [i for i in range(nu) if _support_start(i, knots_u) > u_blend_abs + 1e-9]
    frozen = [i for i in range(nu) if i not in set(free)]
    if len(free) < 2:
        raise RuntimeError("bow refit has no free longitudinal controls")
    slots = [(i, jj) for i in free for jj in range(nv) if jj != 0]
    rows = []
    targets = []
    bow_x = np.array([evaluate_surface(target, float(sample), 0.0)[0] for sample in np.linspace(0.0, 1.0, 120)])
    bow_u = np.linspace(0.0, 1.0, 120)
    for u in np.linspace(u_blend, 1.0, 36):
        bu = _basis_row(nu, float(domain_u.T0 + float(u) * (domain_u.T1 - domain_u.T0)), knots_u)
        x_here = float(evaluate_surface(surface, float(u), 0.0)[0])
        u_bow = float(np.interp(x_here, bow_x, bow_u))
        for v in np.linspace(0.0, 1.0, nv):
            bv = _basis_row(nv, float(domain_v.T0 + float(v) * (domain_v.T1 - domain_v.T0)), knots_v)
            weight = np.outer(bu, bv)
            known = np.zeros(3, dtype=np.float64)
            free_weight = np.zeros(len(slots), dtype=np.float64)
            slot_of = {slot: index for index, slot in enumerate(slots)}
            for i in range(nu):
                for jj in range(nv):
                    w = float(weight[i, jj])
                    if (i, jj) in slot_of:
                        free_weight[slot_of[(i, jj)]] = w
                    else:
                        known += w * controls[i, jj]
            point = evaluate_surface(target, u_bow, float(v))
            point[1] = sign * abs(float(point[1]))
            rows.append(free_weight)
            targets.append(point - known)
    matrix = np.asarray(rows, dtype=np.float64)
    rhs = np.asarray(targets, dtype=np.float64)
    # Hold free controls near the main net so an under-sampled column cannot run away.
    reg = 0.05
    prior = np.vstack([controls[i, jj] for i, jj in slots])
    matrix_aug = np.vstack([matrix, reg * np.eye(len(slots))])
    rhs_aug = np.vstack([rhs, reg * prior])
    solution, *_ = np.linalg.lstsq(matrix_aug, rhs_aug, rcond=None)
    fitted = controls.copy()
    for (i, jj), value in zip(slots, solution):
        fitted[i, jj] = value
    if sign > 0.0:
        fitted[:, :, 1] = np.maximum(fitted[:, :, 1], 0.0)
    else:
        fitted[:, :, 1] = np.minimum(fitted[:, :, 1], 0.0)
    # Keep the stem profile, and close the free centreline controls onto y = 0.
    fitted[:, 0, 0] = controls[:, 0, 0]
    fitted[:, 0, 2] = controls[:, 0, 2]
    fitted[:, 0, 1] = controls[:, 0, 1]
    for i in free:
        fitted[i, 0, 1] = 0.0
    return surface_from_control_net(surface, fitted)


def _refit_deck(
    surface: rhino.NurbsSurface,
    target: rhino.NurbsSurface,
    u_blend: float,
    grid: np.ndarray,
    blend: int,
) -> rhino.NurbsSurface:
    controls = control_net_from_surface(surface)
    nu, nv, _ = controls.shape
    knots_u = _full_knots_from_surface(surface, 0)
    knots_v = _full_knots_from_surface(surface, 1)
    domain_u = surface.Domain(0)
    domain_v = surface.Domain(1)
    u_blend_abs = float(domain_u.T0 + u_blend * (domain_u.T1 - domain_u.T0))
    free = [i for i in range(nu) if _support_start(i, knots_u) > u_blend_abs + 1e-9]
    frozen = [i for i in range(nu) if i not in set(free)]
    mid = nv // 2
    del grid, blend
    slots = [(i, jj) for i in free for jj in range(nv) if jj != mid]
    rows = []
    targets = []
    bow_x = np.array([evaluate_surface(target, float(sample), 0.5)[0] for sample in np.linspace(0.0, 1.0, 120)])
    bow_u = np.linspace(0.0, 1.0, 120)
    for u in np.linspace(u_blend, 1.0, 36):
        bu = _basis_row(nu, float(domain_u.T0 + float(u) * (domain_u.T1 - domain_u.T0)), knots_u)
        x_here = float(evaluate_surface(surface, float(u), 0.5)[0])
        u_bow = float(np.interp(x_here, bow_x, bow_u))
        for v in np.linspace(0.0, 1.0, nv):
            bv = _basis_row(nv, float(domain_v.T0 + float(v) * (domain_v.T1 - domain_v.T0)), knots_v)
            weight = np.outer(bu, bv)
            known = np.zeros(3, dtype=np.float64)
            free_weight = np.zeros(len(slots), dtype=np.float64)
            slot_of = {slot: index for index, slot in enumerate(slots)}
            for i in range(nu):
                for jj in range(nv):
                    w = float(weight[i, jj])
                    if (i, jj) in slot_of:
                        free_weight[slot_of[(i, jj)]] = w
                    else:
                        known += w * controls[i, jj]
            rows.append(free_weight)
            targets.append(evaluate_surface(target, u_bow, float(v)) - known)
    matrix = np.asarray(rows, dtype=np.float64)
    rhs = np.asarray(targets, dtype=np.float64)
    reg = 0.05
    prior = np.vstack([controls[i, jj] for i, jj in slots])
    solution, *_ = np.linalg.lstsq(
        np.vstack([matrix, reg * np.eye(len(slots))]),
        np.vstack([rhs, reg * prior]),
        rcond=None,
    )
    fitted = controls.copy()
    for (i, jj), value in zip(slots, solution):
        fitted[i, jj] = value
    fitted[:, mid, :] = controls[:, mid, :]
    return surface_from_control_net(surface, fitted)


def _require_half_space(port: rhino.NurbsSurface, starboard: rhino.NurbsSurface) -> None:
    for u in np.linspace(0.0, 1.0, 41):
        for v in np.linspace(0.0, 1.0, 17):
            y_port = float(evaluate_surface(port, float(u), float(v))[1])
            y_star = float(evaluate_surface(starboard, float(u), float(v))[1])
            if y_port < -1e-6 or y_star > 1e-6:
                raise RuntimeError(
                    f"rebuilt bow crossed the centreplane: port y={y_port:.6f}, starboard y={y_star:.6f}"
                )
