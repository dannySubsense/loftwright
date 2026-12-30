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
    return y_wl, y_deck, z_keel, np.array([y_scale, z_scale], dtype=np.float64)


# Optimality tolerances for the knot-fairing QP. The Hessian is the identity,
# which is positive definite, so the least-norm lift is unique and the
# regularizer below stays at zero. A positive value would be added only if
# the Hessian were singular.
_QP_HESSIAN_REGULARIZER = 0.0
_QP_FEAS_TOL = 1e-10
_QP_OPT_TOL = 1e-8


def _solve_goldfarb_idnani(
    hessian: np.ndarray,
    linear: np.ndarray,
    normals: np.ndarray,
    bounds: np.ndarray,
) -> np.ndarray:
    """Minimize ``0.5 x^T H x + c^T x`` subject to ``normals.T @ x >= bounds``.

    Goldfarb-Idnani dual active-set method. ``H`` must be positive definite,
    so the minimizer is unique. The solve stops when every constraint slack
    is at least ``-_QP_FEAS_TOL`` and every active multiplier is at least
    ``-_QP_FEAS_TOL``.
    """
    hessian = np.asarray(hessian, dtype=np.float64)
    linear = np.asarray(linear, dtype=np.float64)
    x = np.linalg.solve(hessian, -linear)
    if normals.size == 0:
        return x
    normals = np.asarray(normals, dtype=np.float64)
    bounds = np.asarray(bounds, dtype=np.float64)
    n_constraints = normals.shape[1]
    active: list[int] = []
    multipliers = np.zeros(0, dtype=np.float64)

    def solve_h(rhs: np.ndarray) -> np.ndarray:
        return np.linalg.solve(hessian, rhs)

    for _ in range(40 * (hessian.shape[0] + n_constraints)):
        slack = normals.T @ x - bounds
        violated = [
            index
            for index in range(n_constraints)
            if index not in active and slack[index] < -_QP_FEAS_TOL
        ]
        if not violated:
            if len(multipliers) == 0 or float(np.min(multipliers)) >= -_QP_FEAS_TOL:
                return x
            drop_at = int(np.argmin(multipliers))
            active.pop(drop_at)
            multipliers = np.delete(multipliers, drop_at)
            continue

        added = min(violated, key=lambda index: float(slack[index]))
        added_multiplier = 0.0
        for _inner in range(40 * (hessian.shape[0] + n_constraints)):
            normal = normals[:, added]
            if active:
                active_normals = normals[:, active]
                gram = active_normals.T @ solve_h(active_normals)
                rhs = active_normals.T @ solve_h(normal)
                try:
                    step_multipliers = np.linalg.solve(gram, rhs)
                except np.linalg.LinAlgError:
                    step_multipliers = np.linalg.lstsq(gram, rhs, rcond=None)[0]
                direction = solve_h(normal - active_normals @ step_multipliers)
            else:
                step_multipliers = np.zeros(0, dtype=np.float64)
                direction = solve_h(normal)

            slope = float(normal @ direction)
            gap = float(normal @ x - bounds[added])
            primal_step = np.inf if slope <= _QP_FEAS_TOL else max(0.0, -gap / slope)
            dual_step = np.inf
            drop_at = None
            for index, rate in enumerate(step_multipliers):
                if rate > _QP_FEAS_TOL:
                    candidate = float(multipliers[index] / rate)
                    if candidate < dual_step:
                        dual_step = candidate
                        drop_at = index
            if not np.isfinite(primal_step) and not np.isfinite(dual_step):
                raise RuntimeError("convex knot QP is infeasible")
            step = min(primal_step, dual_step)
            x = x + step * direction
            if len(multipliers):
                multipliers = multipliers - step * step_multipliers
            added_multiplier += step
            if primal_step <= dual_step + 1e-15:
                active.append(added)
                multipliers = np.append(multipliers, added_multiplier)
                break
            if drop_at is None:
                raise RuntimeError("convex knot QP lost a blocking constraint")
            active.pop(drop_at)
            multipliers = np.delete(multipliers, drop_at)
        else:
            raise RuntimeError("convex knot QP did not finish adding a constraint")
    raise RuntimeError("convex knot QP did not converge")


def _fair_convex_knots(xs: np.ndarray, ys: np.ndarray, tol: float = 1e-4) -> tuple[np.ndarray, np.ndarray]:
    """Lift interior knots by the unique least-norm correction that caps moments.

    Natural-cubic moments are linear in the knot values, so the feasible set
    ``moment <= tol`` and ``lift >= 0`` is a convex polyhedron. The objective
    is ``0.5 * (1 + eps) * ||lift||^2`` with ``eps = 0``. The Hessian is the
    identity, which is positive definite, so the minimizer is unique and
    moves continuously when the incoming knots change. The solve is the
    Goldfarb-Idnani active-set QP, accepted only when the moment residual is
    within ``_QP_OPT_TOL``.
    """
    ys = np.array(ys, dtype=np.float64, copy=True)
    n = len(xs)
    moments = _natural_cubic_moments(xs, ys)
    if n < 3 or bool(np.all(moments[1:-1] <= tol + _QP_FEAS_TOL)):
        return ys, moments

    h = np.diff(xs)
    moment_matrix = np.zeros((n, n), dtype=np.float64)
    moment_matrix[0, 0] = 1.0
    moment_matrix[-1, -1] = 1.0
    rhs_jac = np.zeros((n, n), dtype=np.float64)
    for i in range(1, n - 1):
        moment_matrix[i, i - 1] = h[i - 1]
        moment_matrix[i, i] = 2.0 * (h[i - 1] + h[i])
        moment_matrix[i, i + 1] = h[i]
        rhs_jac[i, i - 1] = 6.0 / h[i - 1]
        rhs_jac[i, i] = -6.0 / h[i] - 6.0 / h[i - 1]
        rhs_jac[i, i + 1] = 6.0 / h[i]
    moment_jac = np.linalg.solve(moment_matrix, rhs_jac)
    interior = np.arange(1, n - 1)
    jacobian = moment_jac[np.ix_(interior, interior)]
    # moment(y0 + lift) = moment(y0) + J lift <= tol, and lift >= 0.
    # Written as normals.T @ lift >= bounds.
    normals = np.concatenate([-jacobian.T, np.eye(len(interior))], axis=1)
    bounds = np.concatenate([-(tol - moments[interior]), np.zeros(len(interior))])
    scale = 1.0 + _QP_HESSIAN_REGULARIZER
    lift = _solve_goldfarb_idnani(
        scale * np.eye(len(interior)),
        np.zeros(len(interior)),
        normals,
        bounds,
    )
    lift = np.maximum(lift, 0.0)
    ys[interior] += lift
    moments = _natural_cubic_moments(xs, ys)
    if float(np.max(moments[1:-1])) > tol + _QP_OPT_TOL:
        raise RuntimeError("convex knot QP missed the moment tolerance")
    return ys, moments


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
    span = max(float(span), 1e-6)
    if weights is None:
        weights = [1.0] * len(targets)

    def _rocker_score(a: float, c: float) -> tuple[float, float]:
        b = (z_end + tc - a * span ** 2 - c * span ** 4) / span ** 3
        us = np.linspace(0.0, span, 80)
        d2 = 2.0 * a + 6.0 * b * us + 12.0 * c * us ** 2
        z = -tc + a * us ** 2 + b * us ** 3 + c * us ** 4
        err = 0.0
        for (u, zt), weight in zip(targets, weights):
            zu = -tc + a * u ** 2 + b * u ** 3 + c * u ** 4
            err += float(weight) * (zu - zt) ** 2
        viol = max(0.0, -1e-6 - float(np.min(d2))) + max(0.0, -tc - 1e-5 - float(np.min(z)))
        return err, viol

    # The unconstrained least-squares fit moves continuously with the station
    # targets. Project that fit onto the curvature constraint instead of
    # searching a grid, which can switch basins and jump the keel.
    rows = []
    rhs = []
    for (u, zt), weight in zip(targets, weights):
        scale = float(weight) ** 0.5
        rows.append([scale * (u ** 2 - u ** 3 / span), scale * (u ** 4 - span * u ** 3)])
        rhs.append(scale * (zt + tc - (z_end + tc) * u ** 3 / span ** 3))
    if len(rows) >= 2:
        solved, *_ = np.linalg.lstsq(np.asarray(rows), np.asarray(rhs), rcond=None)
        a, c = float(solved[0]), float(solved[1])
    else:
        a = (z_end + tc) / span ** 2
        c = 0.0
    _err, viol = _rocker_score(a, c)
    if viol > 0.0:
        # Project the least-squares fit onto the curvature and draft
        # constraints. Both the residual and the constraints are linear in
        # (a, c), so this is a strictly convex QP. Its minimizer moves
        # continuously with the station targets. A fixed step search does not.
        design = np.asarray(rows, dtype=np.float64)
        target = np.asarray(rhs, dtype=np.float64)
        hessian = design.T @ design
        linear = -design.T @ target
        end_rise = z_end + tc
        samples = np.linspace(0.0, span, 80)
        normals = []
        bounds = []
        for u in samples:
            # z''(u) = coeff_a * a + coeff_c * c + constant
            curv_a = 2.0 - 6.0 * u / span
            curv_c = 12.0 * u ** 2 - 6.0 * u * span
            curv_0 = 6.0 * u * end_rise / span ** 3
            normals.append([curv_a, curv_c])
            bounds.append(-1e-6 - curv_0)
            z_a = u ** 2 - u ** 3 / span
            z_c = u ** 4 - span * u ** 3
            z_0 = -tc + u ** 3 * end_rise / span ** 3
            normals.append([z_a, z_c])
            bounds.append(-tc - 1e-5 - z_0)
        projected = _solve_goldfarb_idnani(
            hessian,
            linear,
            np.asarray(normals, dtype=np.float64).T,
            np.asarray(bounds, dtype=np.float64),
        )
        a, c = float(projected[0]), float(projected[1])
    b = (z_end + tc - a * span ** 2 - c * span ** 4) / span ** 3
    return np.array([a, b, c], dtype=np.float64)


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


_CURVE_OVERRIDE: dict[str, np.ndarray] | None = None
_SOLVING_SAC = False
_BUILDING_CURVES = False


def _curves_from_stations(
    params: HullParameters,
    y_wl: np.ndarray,
    y_deck: np.ndarray,
    z_keel: np.ndarray,
) -> dict[str, np.ndarray]:
    from loftwright.hull.parametric import placement_layout

    layout = placement_layout(params)
    y_wl = np.asarray(y_wl, dtype=np.float64)
    y_deck = np.asarray(y_deck, dtype=np.float64)
    z_keel = np.asarray(z_keel, dtype=np.float64)
    xi = np.arange(11, dtype=np.float64) / 10.0
    x_st = layout.x_ap + xi * params.lwl_m
    y_transom = min(params.transom_beam_ratio * float(y_wl[1]), 0.80 * float(y_wl[1]))
    # Transom deck flare follows the station-1 deck, with a floor set by the
    # local waterline rather than a fixed metre offset.
    y_deck_transom = max(y_transom, max(params.transom_beam_ratio, 0.78) * float(y_deck[1]))
    draft = effective_canoe_body_draft_m(params)
    z_transom = -min(0.09 * draft, max(0.036 * draft, 0.45 * params.rocker_stern_m))

    x_wl = np.concatenate([[layout.x_stern], x_st[1:10], [layout.x_fp]])
    y_wl_pts = np.concatenate([[y_transom], y_wl[1:10], [0.0]])
    # A natural cubic can hollow where the SAC scales narrow one station.
    y_wl_pts, wl_m = _fair_convex_knots(x_wl, y_wl_pts)
    x_deck = np.concatenate([[layout.x_stern], x_st[1:], [layout.x_bow]])
    y_deck_pts = np.concatenate([[y_deck_transom], y_deck[1:], [0.0]])
    y_deck_pts, deck_m = _fair_convex_knots(x_deck, y_deck_pts)
    y_deck_pts = np.maximum(y_deck_pts, np.concatenate([[y_transom], y_wl[1:10], [0.0, 0.0]]))
    y_deck_pts, deck_m = _fair_convex_knots(x_deck, y_deck_pts)
    # Fairing can lift station 3 past station 4. Station 4 is the family
    # maximum-beam station, so raise only that knot and refair.
    if float(y_wl_pts[4]) < float(y_wl_pts[3]):
        y_wl_pts[4] = float(y_wl_pts[3])
        y_wl_pts, wl_m = _fair_convex_knots(x_wl, y_wl_pts)
    for _ in range(8):
        if float(y_deck_pts[4]) + 1e-12 >= float(y_deck_pts[3]):
            break
        y_deck_pts[4] = float(y_deck_pts[3])
        y_deck_pts, deck_m = _fair_convex_knots(x_deck, y_deck_pts)
    if float(y_deck_pts[4]) < float(y_deck_pts[3]):
        y_deck_pts[4] = float(y_deck_pts[3])
        deck_m = _natural_cubic_moments(x_deck, y_deck_pts)

    x_mid = layout.x_ap + 0.46 * params.lwl_m
    tc = effective_canoe_body_draft_m(params)
    fwd = _fit_convex_rocker(
        span=layout.x_fp - x_mid,
        targets=[(float(x_st[i] - x_mid), float(z_keel[i])) for i in range(5, 10)],
        z_end=0.0,
        tc=tc,
        # Station 6 is the deepest forward station. Weight it so the fitted
        # keel follows that draft instead of averaging it away. Station 9 is
        # weighted so the fitted keel stays deep enough for the family girth
        # band, without collapsing the fine stem mesh.
        weights=[1.0, 2.5, 1.0, 1.0, 1.2],
    )
    aft = _fit_convex_rocker(
        span=x_mid - layout.x_stern,
        targets=[(float(x_mid - x_st[i]), float(z_keel[i])) for i in range(1, 5)],
        z_end=z_transom,
        tc=tc,
        # Station 2 is weighted so the fitted keel follows that draft. The
        # unweighted fit leaves the station-2 bilge outside the family girth band.
        weights=[1.0, 1.5, 1.0, 1.0],
    )
    return {
        "x_wl": x_wl,
        "y_wl": y_wl_pts,
        "wl_m": wl_m,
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


def _match_family_sac(
    params: HullParameters,
    family: str,
    y_wl: np.ndarray,
    y_deck: np.ndarray,
    z_keel: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Scale family stations so the fitted sections follow the closed family SAC."""
    global _CURVE_OVERRIDE, _SOLVING_SAC
    from loftwright.hull.family_sac import immersed_area_m2
    from loftwright.hull.parametric import design_bwl_m, half_section_yz, placement_layout, sac_area_at

    layout = placement_layout(params)
    bwl = design_bwl_m(params)
    tc = effective_canoe_body_draft_m(params)
    y_wl = np.array(y_wl, dtype=np.float64, copy=True)
    y_deck = np.array(y_deck, dtype=np.float64, copy=True)
    z_keel = np.array(z_keel, dtype=np.float64, copy=True)
    station1_beam = float(y_wl[1])
    # Deck flare is a topside dimension. The immersed-area scale applies
    # only below the DWL, to the waterline and the keel.
    flare = np.maximum(y_deck - y_wl, 0.0)
    # Station 6 bilge radius leaves the family band when the area scale
    # widens that waterline. The limit is the family station-6 half-beam
    # after the same LWL and BWL scale, which is 0.830 of this hull's
    # design half-beam.
    family_wl, _, _, _ = family_boundary_stations(family, params.lwl_m, bwl, tc)
    station6_limit = float(family_wl[6])
    _SOLVING_SAC = True
    try:
        for _ in range(8):
            _CURVE_OVERRIDE = _curves_from_stations(params, y_wl, y_deck, z_keel)
            for station in range(1, 10):
                x = layout.x_ap + (station / 10.0) * params.lwl_m
                section = half_section_yz(params, float(x), family=family)
                area = immersed_area_m2(section[:, 0], section[:, 1])
                target = sac_area_at(params, float(x))
                scale = (target / max(area, 1e-9)) ** 0.5
                y_wl[station] *= scale
                z_keel[station] *= scale
            beam_pin = (0.5 * bwl) / max(float(np.max(y_wl[1:10])), 1e-9)
            y_wl *= beam_pin
            flare *= beam_pin
            y_deck = np.maximum(y_wl + flare, y_wl)
            z_keel *= tc / max(float(-np.min(z_keel)), 1e-9)
        # The scaled stations can leave a shallow waterline hollow. Lift the
        # low station just enough for a non-positive second difference.
        for _ in range(8):
            d2 = np.diff(y_wl, 2)
            bad = np.flatnonzero(d2 > 0.0) + 1
            if len(bad) == 0:
                break
            y_wl[bad] += 0.5 * d2[bad - 1]
            y_deck = np.maximum(y_wl + flare, y_wl)
        # Keep the aft waterline from narrowing enough to kink the station 1 join.
        y_wl[1] = max(float(y_wl[1]), 0.96 * station1_beam)
        y_deck = np.maximum(y_wl + flare, y_wl)
        y_deck[1] = max(float(y_deck[1]), float(y_wl[1]))
        # Station 4 is the family maximum-beam station. Keep it at least as
        # wide as its neighbours after the immersed-area scale.
        y_wl[4] = max(float(y_wl[4]), float(y_wl[3]), float(y_wl[5]))
        y_deck[4] = max(float(y_deck[4]), float(y_deck[3]), float(y_deck[5]), float(y_wl[4]))
        y_wl[6] = min(float(y_wl[6]), station6_limit)
        y_deck = np.maximum(y_deck, y_wl)
        beam_pin = (0.5 * bwl) / max(float(np.max(y_wl[1:10])), 1e-9)
        y_wl *= beam_pin
        y_deck *= beam_pin
        y_deck = np.maximum(y_deck, y_wl)
        # Holding station 6 on the family waterline leaves that station and
        # station 7 short of the SAC. Recover the missing area with draft.
        for _ in range(2):
            _CURVE_OVERRIDE = _curves_from_stations(params, y_wl, y_deck, z_keel)
            for station in (6, 7):
                x = layout.x_ap + (station / 10.0) * params.lwl_m
                section = half_section_yz(params, float(x), family=family)
                area = immersed_area_m2(section[:, 0], section[:, 1])
                target = sac_area_at(params, float(x))
                z_keel[station] *= (target / max(area, 1e-9)) ** 0.45
    finally:
        _CURVE_OVERRIDE = None
        _SOLVING_SAC = False
    return y_wl, y_deck, z_keel


def _curves(params: HullParameters, family: str) -> dict[str, np.ndarray]:
    if _CURVE_OVERRIDE is not None:
        return _CURVE_OVERRIDE
    return _curves_cached(params, family)


@lru_cache(maxsize=64)
def _curves_cached(params: HullParameters, family: str) -> dict[str, np.ndarray]:
    from loftwright.hull.parametric import design_bwl_m

    global _BUILDING_CURVES
    _BUILDING_CURVES = True
    try:
        y_wl, y_deck, z_keel, _ = family_boundary_stations(
            family, params.lwl_m, design_bwl_m(params), effective_canoe_body_draft_m(params)
        )
        if family == DEFAULT_SECTION_FAMILY and not _SOLVING_SAC:
            y_wl, y_deck, z_keel = _match_family_sac(params, family, y_wl, y_deck, z_keel)
        return _curves_from_stations(params, y_wl, y_deck, z_keel)
    finally:
        _BUILDING_CURVES = False


def _raw_waterline(params: HullParameters, x: float, family: str) -> float:
    curves = _curves(params, family)
    if float(x) >= float(curves["x_fp"][0]) - 1e-12:
        return 0.0
    return max(0.0, _eval_cubic(curves["x_wl"], curves["y_wl"], curves["wl_m"], float(x)))


def _raw_keel(params: HullParameters, x: float, family: str) -> float:
    from loftwright.hull.parametric import placement_layout

    layout = placement_layout(params)
    curves = _curves(params, family)
    tc = float(curves["tc"][0])
    x_mid = float(curves["x_mid"][0])
    if float(x) >= layout.x_fp:
        return 0.0
    if float(x) <= x_mid:
        return _eval_rocker(curves["aft_rocker"], x_mid - max(float(x), layout.x_stern), tc)
    return _eval_rocker(curves["fwd_rocker"], float(x) - x_mid, tc)


def family_waterline_half_beam(params: HullParameters, x: float, family: str = DEFAULT_SECTION_FAMILY) -> float:
    return _raw_waterline(params, float(x), family)


def family_deck_half_beam(params: HullParameters, x: float, family: str = DEFAULT_SECTION_FAMILY) -> float:
    curves = _curves(params, family)
    if float(x) >= float(curves["x_bow"][0]) - 1e-12:
        return 0.0
    y = _eval_cubic(curves["x_deck"], curves["y_deck"], curves["deck_m"], float(x))
    return max(float(y), family_waterline_half_beam(params, float(x), family), 0.0)


def _forward_rocker_z_slope(
    params: HullParameters, x: float, family: str
) -> tuple[float, float]:
    from loftwright.hull.parametric import placement_layout

    layout = placement_layout(params)
    curves = _curves(params, family)
    tc = float(curves["tc"][0])
    x_mid = float(curves["x_mid"][0])
    u = max(float(x) - x_mid, 0.0)
    z = _eval_rocker(curves["fwd_rocker"], u, tc)
    a, b, c = (float(v) for v in curves["fwd_rocker"])
    slope = 2.0 * a * u + 3.0 * b * u ** 2 + 4.0 * c * u ** 3
    if float(x) >= layout.x_fp:
        z = 0.0
    return float(z), float(slope)


def family_keel_z(params: HullParameters, x: float, family: str = DEFAULT_SECTION_FAMILY) -> float:
    from loftwright.hull.parametric import placement_layout, sheer_z

    layout = placement_layout(params)
    x = float(x)
    curves = _curves(params, family)
    tc = float(curves["tc"][0])
    x_mid = float(curves["x_mid"][0])
    if params.experimental_forefoot and not _BUILDING_CURVES and family == params.section_family:
        from loftwright.hull.forefoot import profile_z

        bow_z = profile_z(params, x)
        if bow_z is not None:
            return bow_z
    if not params.experimental_forefoot and x >= layout.x_fp:
        z_stem = sheer_z(params, layout.x_bow)
        span = max(layout.x_bow - layout.x_fp, 1e-9)
        t = min(1.0, max(0.0, (x - layout.x_fp) / span))
        a, b, c = (float(v) for v in curves["fwd_rocker"])
        u_fp = layout.x_fp - x_mid
        slope_fp = 2.0 * a * u_fp + 3.0 * b * u_fp ** 2 + 4.0 * c * u_fp ** 3
        t2 = t * t
        t3 = t2 * t
        return float((t3 - 2.0 * t2 + t) * slope_fp * span + (-2.0 * t3 + 3.0 * t2) * z_stem)
    if x <= x_mid:
        return _eval_rocker(curves["aft_rocker"], x_mid - max(x, layout.x_stern), tc)
    return _eval_rocker(curves["fwd_rocker"], x - x_mid, tc)
