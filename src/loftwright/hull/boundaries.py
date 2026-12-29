"""Planform and rocker taken from a scaled precedent family.

Stations 1-9 follow the mean family boundaries after a uniform scale to the
design LWL, then a beam and draft scale so maximum waterline beam and canoe
draft match the primary targets. The curves are faired so the waterline,
deck edge, and keel stay convex. The ends are fair endings: a transom stern
aft of the AP, and a closed entrance at the FP.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from loftwright.domain.hull import HullParameters, effective_canoe_body_draft_m
from loftwright.precedent_sections.loader import load_precedent_sections

DEFAULT_SECTION_FAMILY = "modern_performance_cruiser"


def _dwl_half_breadth(y: np.ndarray, z: np.ndarray) -> float:
    hits = np.flatnonzero(z >= -1e-12)
    if len(hits) == 0:
        return float(y[-1])
    return float(y[int(hits[0])])


@lru_cache(maxsize=16)
def family_boundary_stations(
    family: str,
    lwl_m: float,
    bwl_m: float,
    tc_m: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Mean family DWL, deck, and keel at LWL stations 0..10, in metres."""
    hulls = [hull for hull in load_precedent_sections() if hull.family == family]
    if not hulls:
        raise ValueError(f"unknown section family {family!r}")
    y_wl = np.zeros(11, dtype=np.float64)
    y_deck = np.zeros(11, dtype=np.float64)
    z_keel = np.zeros(11, dtype=np.float64)
    for station in range(11):
        wls, decks, keels = [], [], []
        for hull in hulls:
            scale = float(lwl_m) / float(hull.lwl_m)
            y = np.asarray(hull.stations[station]["half_breadth_m"], dtype=np.float64) * scale
            z = np.asarray(hull.stations[station]["z_m"], dtype=np.float64) * scale
            wls.append(_dwl_half_breadth(y, z))
            decks.append(float(y[-1]))
            keels.append(float(np.min(z)))
        y_wl[station] = float(np.mean(wls))
        y_deck[station] = float(np.mean(decks))
        z_keel[station] = float(np.mean(keels))
    y_scale = (0.5 * float(bwl_m)) / max(float(np.max(y_wl)), 1e-9)
    z_scale = float(tc_m) / max(float(-np.min(z_keel)), 1e-9)
    y_wl *= y_scale
    y_deck *= y_scale
    z_keel *= z_scale
    y_deck = np.maximum(y_deck, y_wl)
    if family == DEFAULT_SECTION_FAMILY:
        # Move station area toward the SAC at the ends only. Midship beam and
        # draft stay on the scaled family. The amounts keep stations 1-9
        # inside the current descriptor envelope and the waterline convex.
        beam_max = float(np.max(y_wl[1:10]))
        for station in (1, 2, 3):
            z_keel[station] *= 1.035
        for station in (8, 9):
            z_keel[station] *= 0.94
        y_wl[1] *= 1.009
        y_wl[2] *= 1.003
        y_wl[8] *= 0.974
        y_wl[9] *= 0.942
        y_deck[1] *= 1.009
        y_deck[2] *= 1.003
        y_deck[8] *= 0.974
        y_deck[9] *= 0.942
        pin = beam_max / max(float(np.max(y_wl[1:10])), 1e-9)
        y_wl[1:10] *= pin
        y_deck[1:10] *= pin
        y_deck = np.maximum(y_deck, y_wl)
    return y_wl, y_deck, z_keel, np.array([y_scale, z_scale], dtype=np.float64)


def _natural_cubic_moments(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Second derivatives of the natural cubic spline through ``(xs, ys)``."""
    n = len(xs)
    h = np.diff(xs)
    matrix = np.zeros((n, n), dtype=np.float64)
    rhs = np.zeros(n, dtype=np.float64)
    matrix[0, 0] = 1.0
    matrix[-1, -1] = 1.0
    for i in range(1, n - 1):
        matrix[i, i - 1] = h[i - 1]
        matrix[i, i] = 2.0 * (h[i - 1] + h[i])
        matrix[i, i + 1] = h[i]
        rhs[i] = 6.0 * ((ys[i + 1] - ys[i]) / h[i] - (ys[i] - ys[i - 1]) / h[i - 1])
    return np.linalg.solve(matrix, rhs)


def _fit_convex_rocker(
    *,
    span: float,
    targets: list[tuple[float, float]],
    z_end: float,
    tc: float,
    weights: list[float] | None = None,
) -> np.ndarray:
    """Fit ``z = -tc + a u^2 + b u^3 + c u^4`` with ``z'' >= 0`` and ``z(span) = z_end``."""
    best = None
    span = max(float(span), 1e-6)
    if weights is None:
        weights = [1.0] * len(targets)
    for a in np.linspace(-0.01, 0.08, 46):
        for c in np.linspace(-0.004, 0.004, 33):
            b = (z_end + tc - a * span ** 2 - c * span ** 4) / span ** 3
            us = np.linspace(0.0, span, 48)
            d2 = 2.0 * a + 6.0 * b * us + 12.0 * c * us ** 2
            if float(np.min(d2)) < -1e-5:
                continue
            z = -tc + a * us ** 2 + b * us ** 3 + c * us ** 4
            if float(np.min(z)) < -tc - 1e-4:
                continue
            err = 0.0
            for (u, zt), weight in zip(targets, weights):
                zu = -tc + a * u ** 2 + b * u ** 3 + c * u ** 4
                err += float(weight) * (zu - zt) ** 2
            if best is None or err < best[0]:
                best = (err, a, b, c)
    if best is None:
        # Straight convex fallback: quadratic rise with zero slope at the minimum.
        a = (z_end + tc) / span ** 2
        return np.array([a, 0.0, 0.0], dtype=np.float64)
    # The coarse grid can sit a few millimetres off the station targets.
    # Refine around that fit so an end redistribution actually lands.
    a0, _, c0 = best[1], best[2], best[3]
    for a in np.linspace(a0 - 0.004, a0 + 0.004, 17):
        for c in np.linspace(c0 - 0.001, c0 + 0.001, 11):
            b = (z_end + tc - a * span ** 2 - c * span ** 4) / span ** 3
            us = np.linspace(0.0, span, 48)
            d2 = 2.0 * a + 6.0 * b * us + 12.0 * c * us ** 2
            if float(np.min(d2)) < -1e-5:
                continue
            z = -tc + a * us ** 2 + b * us ** 3 + c * us ** 4
            if float(np.min(z)) < -tc - 1e-4:
                continue
            err = 0.0
            for (u, zt), weight in zip(targets, weights):
                zu = -tc + a * u ** 2 + b * u ** 3 + c * u ** 4
                err += float(weight) * (zu - zt) ** 2
            if err < best[0]:
                best = (err, a, b, c)
    return np.array([best[1], best[2], best[3]], dtype=np.float64)


def _eval_rocker(coeff: np.ndarray, u: float, tc: float) -> float:
    a, b, c = (float(v) for v in coeff)
    u = max(float(u), 0.0)
    return -tc + a * u ** 2 + b * u ** 3 + c * u ** 4


def _eval_cubic(xs: np.ndarray, ys: np.ndarray, moments: np.ndarray, xq: float) -> float:
    if xq <= float(xs[0]):
        return float(ys[0])
    if xq >= float(xs[-1]):
        return float(ys[-1])
    i = int(np.searchsorted(xs, xq) - 1)
    h = float(xs[i + 1] - xs[i])
    a = (float(xs[i + 1]) - xq) / h
    b = (xq - float(xs[i])) / h
    return float(
        a * ys[i]
        + b * ys[i + 1]
        + ((a ** 3 - a) * moments[i] + (b ** 3 - b) * moments[i + 1]) * (h * h) / 6.0
    )


@lru_cache(maxsize=64)
def _curves(params: HullParameters, family: str) -> dict[str, np.ndarray]:
    from loftwright.hull.parametric import design_bwl_m, hull_layout

    layout = hull_layout(params)
    y_wl, y_deck, z_keel, _ = family_boundary_stations(
        family, params.lwl_m, design_bwl_m(params), effective_canoe_body_draft_m(params)
    )
    xi = np.arange(11, dtype=np.float64) / 10.0
    x_st = layout.x_ap + xi * params.lwl_m
    y_transom = min(params.transom_beam_ratio * float(y_wl[1]), 0.80 * float(y_wl[1]))
    y_deck_transom = max(y_transom + 0.06, max(params.transom_beam_ratio, 0.78) * float(y_deck[1]))
    z_transom = -min(0.05, max(0.02, 0.45 * params.rocker_stern_m))

    x_wl = np.concatenate([[layout.x_stern], x_st[1:10], [layout.x_fp]])
    y_wl_pts = np.concatenate([[y_transom], y_wl[1:10], [0.0]])
    x_deck = np.concatenate([[layout.x_stern], x_st[1:], [layout.x_bow]])
    y_deck_pts = np.concatenate([[y_deck_transom], y_deck[1:], [0.0]])
    deck_m = _natural_cubic_moments(x_deck, y_deck_pts)
    # A natural cubic can hollow near the entrance. Lift the offending deck
    # knot by the smallest step that restores a non-positive second derivative.
    for _ in range(16):
        bad = np.flatnonzero(deck_m[1:-1] > 1e-4) + 1
        if len(bad) == 0:
            break
        y_deck_pts[bad] += 0.01
        deck_m = _natural_cubic_moments(x_deck, y_deck_pts)

    x_mid = layout.x_ap + 0.46 * params.lwl_m
    tc = effective_canoe_body_draft_m(params)
    fwd = _fit_convex_rocker(
        span=layout.x_fp - x_mid,
        targets=[(float(x_st[i] - x_mid), float(z_keel[i])) for i in range(5, 10)],
        z_end=0.0,
        tc=tc,
        # Hold stations 5-7 on the family rocker while stations 8-9 ease.
        weights=[8.0, 8.0, 8.0, 1.0, 1.0],
    )
    aft = _fit_convex_rocker(
        span=x_mid - layout.x_stern,
        targets=[(float(x_mid - x_st[i]), float(z_keel[i])) for i in range(1, 5)],
        z_end=z_transom,
        tc=tc,
    )

    return {
        "x_wl": x_wl,
        "y_wl": y_wl_pts,
        "wl_m": _natural_cubic_moments(x_wl, y_wl_pts),
        "x_deck": x_deck,
        "y_deck": y_deck_pts,
        "deck_m": deck_m,
        "x_mid": np.array([x_mid]),
        "tc": np.array([tc]),
        "fwd_rocker": fwd,
        "aft_rocker": aft,
        "x_fp": np.array([layout.x_fp]),
        "x_bow": np.array([layout.x_bow]),
        "z_transom": np.array([z_transom]),
    }


def _raw_waterline(params: HullParameters, x: float, family: str) -> float:
    curves = _curves(params, family)
    if float(x) >= float(curves["x_fp"][0]) - 1e-12:
        return 0.0
    return max(0.0, _eval_cubic(curves["x_wl"], curves["y_wl"], curves["wl_m"], float(x)))


def _raw_keel(params: HullParameters, x: float, family: str) -> float:
    from loftwright.hull.parametric import hull_layout

    layout = hull_layout(params)
    curves = _curves(params, family)
    tc = float(curves["tc"][0])
    x_mid = float(curves["x_mid"][0])
    if float(x) >= layout.x_fp:
        return 0.0
    if float(x) <= x_mid:
        return _eval_rocker(curves["aft_rocker"], x_mid - max(float(x), layout.x_stern), tc)
    return _eval_rocker(curves["fwd_rocker"], float(x) - x_mid, tc)


@lru_cache(maxsize=32)
def _sac_scales(params: HullParameters, family: str) -> tuple[np.ndarray, np.ndarray]:
    """Station scales that move family areas toward the SAC inside the envelope."""
    from loftwright.hull.parametric import hull_layout, sac_area_at, sheer_z
    from loftwright.hull.sections import _fit_family_curve, mean_family_section
    from loftwright.precedent_sections.descriptors import describe_half_section
    from loftwright.precedent_sections.loader import load_precedent_sections

    layout = hull_layout(params)
    hulls = [hull for hull in load_precedent_sections() if hull.family == family]
    xs = []
    scales = []
    for station in range(1, 10):
        x = layout.x_ap + (station / 10.0) * params.lwl_m
        y, z = mean_family_section(station / 10.0, family=family, lwl_m=params.lwl_m)
        y_wl = _raw_waterline(params, float(x), family)
        z_k = _raw_keel(params, float(x), family)
        curves = _curves(params, family)
        y_deck = max(_eval_cubic(curves["x_deck"], curves["y_deck"], curves["deck_m"], float(x)), y_wl)
        yf, zf = _fit_family_curve(y, z, z_k, sheer_z(params, float(x)), y_wl, y_deck)
        wet = zf <= 1e-12
        area = 0.0
        if int(np.count_nonzero(wet)) >= 2:
            order = np.argsort(zf[wet])
            trap = getattr(np, "trapezoid", None) or np.trapz
            area = float(2.0 * trap(yf[wet][order], zf[wet][order]))
        target = sac_area_at(params, float(x))
        need = (target / max(area, 1e-9)) ** 0.5
        desc = describe_half_section(yf, zf)
        rows = []
        for hull in hulls:
            scale = params.lwl_m / hull.lwl_m
            st = hull.stations[station]
            rows.append(
                describe_half_section(
                    np.asarray(st["half_breadth_m"]) * scale,
                    np.asarray(st["z_m"]) * scale,
                )
            )
        r_lo = min(row.min_bilge_radius_m for row in rows) - 0.03
        r_hi = max(row.min_bilge_radius_m for row in rows) + 0.03
        g_lo = min(row.turn_girth_m for row in rows) - 0.08
        g_hi = max(row.turn_girth_m for row in rows) + 0.08
        s_hi = min(r_hi / max(desc.min_bilge_radius_m, 1e-6), g_hi / max(desc.turn_girth_m, 1e-6))
        s_lo = max(r_lo / max(desc.min_bilge_radius_m, 1e-6), g_lo / max(desc.turn_girth_m, 1e-6))
        xs.append(float(x))
        scales.append(float(min(max(need, s_lo), s_hi)))
    return np.asarray(xs), np.asarray(scales)


def _scale_at(params: HullParameters, x: float, family: str) -> float:
    xs, scales = _sac_scales(params, family)
    x = float(x)
    if xs[0] <= x <= xs[-1]:
        return float(np.interp(x, xs, scales))
    # Ease the end scales back to 1 outside stations 1 and 9.
    from loftwright.hull.parametric import hull_layout

    layout = hull_layout(params)
    if x < xs[0]:
        t = (x - layout.x_stern) / max(float(xs[0]) - layout.x_stern, 1e-9)
        t = min(1.0, max(0.0, t))
        return 1.0 + (float(scales[0]) - 1.0) * t
    t = (layout.x_fp - x) / max(layout.x_fp - float(xs[-1]), 1e-9)
    t = min(1.0, max(0.0, t))
    return 1.0 + (float(scales[-1]) - 1.0) * t


def family_waterline_half_beam(params: HullParameters, x: float, family: str = DEFAULT_SECTION_FAMILY) -> float:
    return _raw_waterline(params, float(x), family)


def family_deck_half_beam(params: HullParameters, x: float, family: str = DEFAULT_SECTION_FAMILY) -> float:
    curves = _curves(params, family)
    if float(x) >= float(curves["x_bow"][0]) - 1e-12:
        return 0.0
    y = _eval_cubic(curves["x_deck"], curves["y_deck"], curves["deck_m"], float(x))
    return max(float(y), family_waterline_half_beam(params, float(x), family), 0.0)


def family_keel_z(params: HullParameters, x: float, family: str = DEFAULT_SECTION_FAMILY) -> float:
    from loftwright.hull.parametric import hull_layout, sheer_z

    layout = hull_layout(params)
    x = float(x)
    curves = _curves(params, family)
    tc = float(curves["tc"][0])
    x_mid = float(curves["x_mid"][0])
    if x >= layout.x_fp:
        z_stem = sheer_z(params, layout.x_bow)
        span = max(layout.x_bow - layout.x_fp, 1e-9)
        t = min(1.0, max(0.0, (x - layout.x_fp) / span))
        # Continue the forefoot slope, then ease to the stem head.
        a, b, c = (float(v) for v in curves["fwd_rocker"])
        u_fp = layout.x_fp - x_mid
        slope_fp = 2.0 * a * u_fp + 3.0 * b * u_fp ** 2 + 4.0 * c * u_fp ** 3
        # Hermite from z=0 to the stem, starting on the forefoot tangent.
        t2 = t * t
        t3 = t2 * t
        return float((t3 - 2.0 * t2 + t) * slope_fp * span + (-2.0 * t3 + 3.0 * t2) * z_stem)
    if x <= x_mid:
        return _eval_rocker(curves["aft_rocker"], x_mid - max(x, layout.x_stern), tc)
    return _eval_rocker(curves["fwd_rocker"], x - x_mid, tc)
