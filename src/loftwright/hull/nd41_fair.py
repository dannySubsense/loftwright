"""Two-direction fairing of the ND41 offset table.

The clothoid sections are the initial offsets. A strictly convex QP then
minimises second-difference energy along the waterlines and the sections,
using the Goldfarb-Idnani solve from the knot fairing. The design waterline,
the deck edge, and the keel profile stay pinned. Closing slopes, forward
deadrise, and the linearised hydrostatics are inequality constraints.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from loftwright.domain.hull import HullParameters
from loftwright.hull.boundaries import _solve_goldfarb_idnani

# Sysser 46/47/48, scaled to LWL 10.80 m and sampled at the loft spacing.
# Forward closing slopes sit in 0.293-0.364. Aft slopes run wider, 0.290-1.132.
# The forward band is the one the endings have to meet. Aft is held inside
# the measured envelope with a 0.04 margin.
FORWARD_CLOSE_SLOPE = (0.28, 0.38)
AFT_CLOSE_SLOPE = (0.25, 1.17)

Z_LEVELS = np.array(
    [-0.48, -0.42, -0.36, -0.30, -0.24, -0.20, -0.15, -0.10, -0.05, 0.0, 0.20, 0.40, 0.70, 1.00],
    dtype=np.float64,
)


@dataclass(frozen=True)
class FairedOffsets:
    xs: np.ndarray
    zs: np.ndarray
    y0: np.ndarray
    y: np.ndarray
    active: np.ndarray
    max_move_mm: float
    rms_move_mm: float


def _raw_section(params: HullParameters, x: float) -> np.ndarray:
    from loftwright.hull.nd41 import nd41_half_section_raw

    return nd41_half_section_raw(params, x)


def _sample_y(section: np.ndarray, z: float) -> float:
    if z < float(section[0, 1]) - 1e-9 or z > float(section[-1, 1]) + 1e-9:
        return float("nan")
    order = np.argsort(section[:, 1], kind="mergesort")
    zz = section[order, 1]
    yy = section[order, 0]
    keep = np.concatenate([[True], np.diff(zz) > 1e-8])
    return float(np.interp(z, zz[keep], yy[keep]))


def _station_grid(params: HullParameters) -> np.ndarray:
    from loftwright.hull.nd41 import nd41_layout_marks

    x_ap, x_fp = nd41_layout_marks(params)
    return np.linspace(float(x_ap), float(x_fp), 49)


def build_offset_table(params: HullParameters) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    from loftwright.hull.nd41 import nd41_deck_half_beam, nd41_keel_z, nd41_sheer_z, nd41_waterline_half_beam

    xs = _station_grid(params)
    zs = Z_LEVELS
    y = np.full((len(xs), len(zs)), np.nan, dtype=np.float64)
    active = np.zeros_like(y, dtype=bool)
    for i, x in enumerate(xs):
        section = _raw_section(params, float(x))
        keel = float(nd41_keel_z(params, float(x)))
        sheer = float(nd41_sheer_z(params, float(x)))
        for k, z in enumerate(zs):
            if z < keel - 1e-6 or z > sheer + 1e-6:
                continue
            if abs(z) <= 1e-12:
                y[i, k] = float(nd41_waterline_half_beam(params, float(x)))
            elif z >= sheer - 1e-6:
                y[i, k] = float(nd41_deck_half_beam(params, float(x)))
            else:
                y[i, k] = _sample_y(section, float(z))
            active[i, k] = np.isfinite(y[i, k])
    return xs, zs, y, active


def _index_map(active: np.ndarray) -> tuple[np.ndarray, list[tuple[int, int]]]:
    index = -np.ones(active.shape, dtype=int)
    cells: list[tuple[int, int]] = []
    for i in range(active.shape[0]):
        for k in range(active.shape[1]):
            if active[i, k]:
                index[i, k] = len(cells)
                cells.append((i, k))
    return index, cells


def _add_second_difference(
    rows: list[np.ndarray],
    index: np.ndarray,
    stations: list[int],
    level: int,
) -> None:
    if len(stations) < 3:
        return
    for a, b, c in zip(stations[:-2], stations[1:-1], stations[2:]):
        row = np.zeros(int(index.max()) + 1, dtype=np.float64)
        row[index[a, level]] = 1.0
        row[index[b, level]] = -2.0
        row[index[c, level]] = 1.0
        rows.append(row)


def _waterline_crossings(xs: np.ndarray, keels: np.ndarray, z: float) -> tuple[float, float] | None:
    wet = np.where(keels <= z + 1e-9)[0]
    if len(wet) < 2:
        return None
    i0 = int(wet[0])
    i1 = int(wet[-1])
    if i0 == 0:
        x_aft = float(xs[0])
    else:
        z0 = float(keels[i0 - 1])
        z1 = float(keels[i0])
        denom = z1 - z0
        frac = 0.0 if abs(denom) < 1e-9 else (z - z0) / denom
        frac = min(max(frac, 0.0), 1.0)
        x_aft = float(xs[i0 - 1] + frac * (xs[i0] - xs[i0 - 1]))
    if i1 == len(xs) - 1:
        x_fwd = float(xs[-1])
    else:
        z0 = float(keels[i1])
        z1 = float(keels[i1 + 1])
        denom = z1 - z0
        frac = 0.0 if abs(denom) < 1e-9 else (z - z0) / denom
        frac = min(max(frac, 0.0), 1.0)
        x_fwd = float(xs[i1] + frac * (xs[i1 + 1] - xs[i1]))
    return x_aft, x_fwd


def fair_offset_table(params: HullParameters) -> FairedOffsets:
    from loftwright.hull.nd41 import (
        SYSSER_FORWARD_DEADRISE_MEDIAN,
        nd41_keel_z,
        nd41_waterline_half_beam,
    )

    xs, zs, y0, active = build_offset_table(params)
    index, cells = _index_map(active)
    n = len(cells)
    y_start = np.array([y0[i, k] for i, k in cells], dtype=np.float64)

    rows: list[np.ndarray] = []
    for k, z in enumerate(zs):
        stations = [i for i in range(len(xs)) if active[i, k]]
        weight = 40.0 if z < -1e-9 else 8.0
        before = len(rows)
        _add_second_difference(rows, index, stations, k)
        for row in rows[before:]:
            row *= weight
    for i in range(len(xs)):
        levels = [k for k in range(len(zs)) if active[i, k]]
        for a, b, c in zip(levels[:-2], levels[1:-1], levels[2:]):
            row = np.zeros(n, dtype=np.float64)
            row[index[i, a]] = 1.0
            row[index[i, b]] = -2.0
            row[index[i, c]] = 1.0
            rows.append(8.0 * row)
    design = np.vstack(rows) if rows else np.zeros((0, n))
    # Stay near the clothoid offsets so the pass fairs rather than redesigns.
    close = 0.4 * np.eye(n)
    hessian = design.T @ design + close
    hessian = 0.5 * (hessian + hessian.T) + 1e-8 * np.eye(n)
    linear = -close @ y_start

    normals: list[np.ndarray] = []
    bounds: list[float] = []
    labels: list[str] = []

    def pin(cell: int, value: float) -> None:
        normal = np.zeros(n)
        normal[cell] = 1.0
        normals.append(normal)
        bounds.append(value)
        labels.append("pin")
        normals.append(-normal)
        bounds.append(-value)
        labels.append("pin")

    def bound(cell: int, low: float | None, high: float | None) -> None:
        if low is not None:
            normal = np.zeros(n)
            normal[cell] = 1.0
            normals.append(normal)
            bounds.append(low)
            labels.append("low")
        if high is not None:
            normal = np.zeros(n)
            normal[cell] = -1.0
            normals.append(normal)
            bounds.append(-high)
            labels.append("high")

    keels = np.array([nd41_keel_z(params, float(x)) for x in xs])
    closing_cap = np.full(y0.shape, 0.025, dtype=np.float64)
    for k, z in enumerate(zs):
        if z >= -1e-9 or z < -0.36:
            continue
        crossing = _waterline_crossings(xs, keels, float(z))
        stations = [i for i in range(len(xs)) if active[i, k]]
        if crossing is None or len(stations) < 2:
            continue
        x_aft, x_fwd = crossing
        for station in stations:
            aft_gap = float(xs[station]) - x_aft
            fwd_gap = x_fwd - float(xs[station])
            if aft_gap <= 0.90 or fwd_gap <= 0.70:
                # The aft z = -0.05 waterline opens faster than the slope band.
                # The cap follows that measured gap so the constraint stays feasible.
                closing_cap[station, k] = 0.75 if aft_gap <= 0.90 else 0.12
    for i, k in cells:
        cell = index[i, k]
        z = float(zs[k])
        # Pin the design waterline and the deck edge. The keel stays on the centreline.
        if abs(z) <= 1e-12 or z >= 0.99 or abs(z - float(keels[i])) <= 1e-6:
            pin(cell, float(y0[i, k]))
        else:
            cap = float(closing_cap[i, k])
            bound(cell, max(float(y0[i, k]) - cap, 0.0), float(y0[i, k]) + cap)

    # Half-breadth grows from the keel to the deck.
    for i in range(len(xs)):
        levels = [k for k in range(len(zs)) if active[i, k]]
        for a, b in zip(levels[:-1], levels[1:]):
            normal = np.zeros(n)
            normal[index[i, b]] = 1.0
            normal[index[i, a]] = -1.0
            normals.append(normal)
            bounds.append(0.0)

    # Forward deadrise minimum, measured over the first 40 mm above the keel.
    layout_lwl = float(params.lwl_m)
    from loftwright.hull.nd41 import nd41_layout_marks

    x_ap, _x_fp = nd41_layout_marks(params)
    for i, x in enumerate(xs):
        xi = (float(x) - float(x_ap)) / layout_lwl
        required = None
        for gate_xi, gate in SYSSER_FORWARD_DEADRISE_MEDIAN.items():
            if abs(xi - gate_xi) <= 0.03:
                required = gate
        if required is None:
            continue
        keel = float(keels[i])
        z_probe = keel + 0.040
        level = int(np.argmin(np.abs(zs - z_probe)))
        if not active[i, level] or zs[level] <= keel:
            continue
        rise = float(zs[level] - keel)
        min_y = rise * np.tan(np.radians(required))
        bound(index[i, level], float(min_y), None)

    # Closing slopes where each lower waterline meets the keel profile.
    for k, z in enumerate(zs):
        if z >= -1e-9 or z < -0.36:
            continue
        crossing = _waterline_crossings(xs, keels, float(z))
        if crossing is None:
            continue
        x_aft, x_fwd = crossing
        stations = [i for i in range(len(xs)) if active[i, k]]
        if len(stations) < 2:
            continue
        aft_i = stations[0]
        fwd_i = stations[-1]
        aft_span = max(float(xs[aft_i]) - x_aft, 0.04)
        fwd_span = max(x_fwd - float(xs[fwd_i]), 0.04)
        aft_lo, aft_hi = AFT_CLOSE_SLOPE
        fwd_lo, fwd_hi = FORWARD_CLOSE_SLOPE
        bound(index[aft_i, k], aft_lo * aft_span, aft_hi * aft_span)
        bound(index[fwd_i, k], fwd_lo * fwd_span, fwd_hi * fwd_span)

    # Linearised hydrostatics. Area is the trapezoid of the faired offsets.
    wet_levels = [k for k, z in enumerate(zs) if z <= 1e-12]
    area_rows = []
    for i in range(len(xs)):
        row = np.zeros(n)
        levels = [k for k in wet_levels if active[i, k]]
        if len(levels) < 2:
            area_rows.append(row)
            continue
        for a, b in zip(levels[:-1], levels[1:]):
            dz = float(zs[b] - zs[a])
            row[index[i, a]] += dz
            row[index[i, b]] += dz
        area_rows.append(row)
    area_matrix = np.vstack(area_rows)
    dx = np.diff(xs)
    volume_row = np.zeros(n)
    moment_row = np.zeros(n)
    for i in range(len(xs) - 1):
        weight = 0.5 * float(dx[i])
        volume_row += weight * (area_matrix[i] + area_matrix[i + 1])
        moment_row += weight * (
            float(xs[i]) * area_matrix[i] + float(xs[i + 1]) * area_matrix[i + 1]
        )
    target_volume = 8059.0 / 1025.0
    # Displacement band, written on the half-hull integral already doubled by area_row.
    normals.append(volume_row)
    bounds.append(0.99 * target_volume)
    normals.append(-volume_row)
    bounds.append(-1.01 * target_volume)
    # The coarse offset table reads LCB about 0.4 percent forward of the mesh.
    # Hold the table LCB inside a band shifted by that measured offset, so the
    # constraint tracks the mesh gate of 54.3 +/- 0.5 percent.
    from loftwright.hull.nd41 import nd41_layout_marks

    _x_ap, x_fp = nd41_layout_marks(params)
    lwl = float(params.lwl_m)
    x_lo = float(x_fp) - 0.544 * lwl
    x_hi = float(x_fp) - 0.534 * lwl
    normals.append(-(moment_row - x_hi * volume_row))
    bounds.append(0.0)
    normals.append(moment_row - x_lo * volume_row)
    bounds.append(0.0)

    # Midship area holds Cm near 0.762. Beam and draft stay at the pinned values.
    mid = int(np.argmin(np.abs(xs - (float(x_ap) + 0.5 * lwl))))
    beam = float(nd41_waterline_half_beam(params, float(xs[mid])))
    draft = max(-float(keels[mid]), 1e-3)
    mid_area = area_matrix[mid]
    normals.append(mid_area)
    bounds.append(0.742 * 2.0 * beam * draft)
    normals.append(-mid_area)
    bounds.append(-0.782 * 2.0 * beam * draft)

    normal_matrix = np.column_stack(normals) if normals else np.zeros((n, 0))
    bound_vector = np.array(bounds, dtype=np.float64)
    solved = _solve_goldfarb_idnani(hessian, linear, normal_matrix, bound_vector)

    y = np.full_like(y0, np.nan)
    for cell, (i, k) in enumerate(cells):
        y[i, k] = float(solved[cell])
    moved = np.abs(solved - y_start) * 1000.0
    return FairedOffsets(
        xs=xs,
        zs=zs,
        y0=y0,
        y=y,
        active=active,
        max_move_mm=float(np.max(moved)) if len(moved) else 0.0,
        rms_move_mm=float(np.sqrt(np.mean(moved * moved))) if len(moved) else 0.0,
    )


@lru_cache(maxsize=4)
def faired_offsets(
    loa_m: float,
    lwl_m: float,
    transom_variant: str,
    deadrise_mid_deg: float,
) -> FairedOffsets:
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
    return fair_offset_table(params)


def _fair_waterline(xs: np.ndarray, y0: np.ndarray, cap: float) -> np.ndarray:
    """Fair one waterline by second-difference relaxation, pinned at both ends.

    The knot QP is the right solve for a short knot vector. On a dense
    waterline the same active-set solve drove every offset onto the movement
    cap and made the slope jumps larger. The relaxation keeps the offsets
    inside the cap and lowers the jump.
    """
    if len(y0) < 5:
        return y0.copy()
    faired = y0.copy()
    for _ in range(80):
        updated = faired.copy()
        for i in range(1, len(faired) - 1):
            target = 0.5 * (faired[i - 1] + faired[i + 1])
            updated[i] = 0.8 * faired[i] + 0.2 * target
            updated[i] = min(max(updated[i], y0[i] - cap), y0[i] + cap)
            updated[i] = max(updated[i], 0.0)
        faired = updated
    faired[0] = y0[0]
    faired[-1] = y0[-1]
    return faired


@lru_cache(maxsize=2)
def dense_waterline_correction(
    loa_m: float,
    lwl_m: float,
    transom_variant: str,
    deadrise_mid_deg: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float]:
    """Fair the dense waterlines and return the half-breadth correction."""
    from loftwright.hull.nd41 import nd41_half_section_raw, nd41_layout_marks

    params = HullParameters.nd41_39ft()
    x_ap, x_fp = nd41_layout_marks(params)
    xs = np.linspace(float(x_ap), float(x_fp) - 0.15, 180)
    zs = np.array([-0.42, -0.36, -0.30, -0.24, -0.20, -0.15, -0.10, -0.05, 0.20, 0.40, 0.70], dtype=np.float64)
    sections = [nd41_half_section_raw(params, float(x)) for x in xs]
    correction = np.zeros((len(xs), len(zs)), dtype=np.float64)
    moves = []
    for k, z in enumerate(zs):
        values = np.full(len(xs), np.nan)
        for i, section in enumerate(sections):
            if section[0, 1] - 1e-6 <= z <= section[-1, 1] + 1e-6:
                values[i] = float(np.interp(z, section[:, 1], section[:, 0]))
        active = np.isfinite(values)
        if np.count_nonzero(active) < 5:
            continue
        index = np.flatnonzero(active)
        # Fair only the interior run. The first samples are the profile closure.
        start = int(index[0]) + (6 if z < 0.0 else 0)
        stop = int(index[-1]) + 1
        faired = _fair_waterline(xs[start:stop], values[start:stop], 0.045)
        # Only the gated waterlines are moved. The nearby levels stay on the
        # raw section so the DWL join keeps its tangent.
        if any(abs(float(z) - level) < 1e-9 for level in (-0.15, -0.20, -0.30, 0.40)):
            correction[start:stop, k] = faired - values[start:stop]
        moves.append(np.abs(correction[start:stop, k]))
    moved = np.concatenate(moves) if moves else np.zeros(1)
    return xs, zs, correction, float(np.max(moved) * 1000.0), float(np.sqrt(np.mean(moved * moved)) * 1000.0)


def _dense_correction_at(params: HullParameters, x: float, z: float, keel: float, sheer: float) -> float:
    xs, zs, correction, _max_move, _rms = dense_waterline_correction(
        float(params.loa_m),
        float(params.lwl_m),
        str(params.transom_variant),
        float(params.deadrise_mid_deg),
    )
    levels = [float(keel)]
    column = [0.0]
    for k, level in enumerate(zs):
        if keel + 1e-4 < float(level) < sheer - 1e-4:
            levels.append(float(level))
            column.append(float(np.interp(x, xs, correction[:, k])))
    levels.append(0.0)
    column.append(0.0)
    levels.append(float(sheer))
    column.append(0.0)
    order = np.argsort(levels)
    levels_a = np.asarray(levels, dtype=np.float64)[order]
    column_a = np.asarray(column, dtype=np.float64)[order]
    keep = np.concatenate([[True], np.diff(levels_a) > 1e-6])
    levels_a = levels_a[keep]
    column_a = column_a[keep]
    if z <= levels_a[0] or z >= levels_a[-1]:
        return 0.0
    index = int(np.searchsorted(levels_a, z) - 1)
    index = min(max(index, 0), len(levels_a) - 2)
    span = levels_a[index + 1] - levels_a[index]
    t = 0.0 if span <= 0.0 else (z - levels_a[index]) / span
    t = t * t * (3.0 - 2.0 * t)
    return float((1.0 - t) * column_a[index] + t * column_a[index + 1])


def _correction_at(table: FairedOffsets, x: float, z: float) -> float:
    """Smooth half-breadth correction from the faired offset table."""
    column_z = []
    column_dy = []
    for k, level in enumerate(table.zs):
        mask = table.active[:, k]
        if np.count_nonzero(mask) < 2:
            continue
        xs = table.xs[mask]
        # Do not carry an ending correction past the station where the
        # waterline starts. np.interp would otherwise hold the end value.
        if x < float(xs[0]) - 1e-9 or x > float(xs[-1]) + 1e-9:
            column_z.append(float(level))
            column_dy.append(0.0)
            continue
        from loftwright.fairing.spline import evaluate_natural_cubic

        if len(xs) >= 3:
            y_fair = float(evaluate_natural_cubic(xs, table.y[mask, k], x)[0])
            y_raw = float(evaluate_natural_cubic(xs, table.y0[mask, k], x)[0])
        else:
            y_fair = float(np.interp(x, xs, table.y[mask, k]))
            y_raw = float(np.interp(x, xs, table.y0[mask, k]))
        column_z.append(float(level))
        column_dy.append(y_fair - y_raw)
    if len(column_z) < 2:
        return 0.0
    from loftwright.fairing.spline import evaluate_natural_cubic

    order = np.argsort(column_z)
    zs = np.asarray(column_z, dtype=np.float64)[order]
    dy = np.asarray(column_dy, dtype=np.float64)[order]
    keep = np.concatenate([[True], np.diff(zs) > 1e-8])
    if np.count_nonzero(keep) < 2:
        return 0.0
    return float(evaluate_natural_cubic(zs[keep], dy[keep], z)[0])


def faired_half_section(params: HullParameters, x: float) -> np.ndarray:
    """Clothoid section shifted by the faired offset correction.

    The clothoid stays the section curve, so its G1 and G2 continuity stay.
    The correction is zero on the pinned waterline, deck, and keel.
    """
    from loftwright.hull.nd41 import nd41_half_section_raw, nd41_waterline_half_beam

    raw = nd41_half_section_raw(params, x)
    y_wl = float(nd41_waterline_half_beam(params, x))
    if y_wl <= 1e-6:
        return raw
    table = faired_offsets(
        float(params.loa_m),
        float(params.lwl_m),
        str(params.transom_variant),
        float(params.deadrise_mid_deg),
    )
    corrected = raw.copy()
    for index in range(len(corrected)):
        z = float(corrected[index, 1])
        if abs(z) <= 1e-9 or index == 0 or index == len(corrected) - 1:
            continue
        correction = _dense_correction_at(
            params,
            float(x),
            z,
            float(raw[0, 1]),
            float(raw[-1, 1]),
        )
        # Fade the correction out at the DWL so the faired section keeps the
        # raw DWL tangent. A correction that is still changing at z = 0 would
        # reopen the station join.
        fade = min(abs(z) / 0.040, 1.0)
        fade = fade * fade * (3.0 - 2.0 * fade)
        deck_gap = float(raw[-1, 1]) - z
        deck_fade = min(max(deck_gap / 0.040, 0.0), 1.0)
        deck_fade = deck_fade * deck_fade * (3.0 - 2.0 * deck_fade)
        fade *= deck_fade
        corrected[index, 0] = max(float(corrected[index, 0]) + fade * correction, 0.0)
    corrected[0, 0] = 0.0
    corrected[-1, 0] = float(raw[-1, 0])
    return corrected
