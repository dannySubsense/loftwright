"""Degree-3 interpolating NURBS construction for rhino3dm.

rhino3dm 9.2.0 does not expose ``NurbsSurface.CreateThroughPoints``, so this
module builds a clamped bicubic interpolant from an original tensor-product
global interpolation (Piegl and Tiller, *The NURBS Book*, algorithms A9.1
and A9.4) and writes the resulting control net into ``NurbsSurface.Create``.
Hull sides replace the longitudinal interpolant with Fritsch-Carlson
monotone cubics so the stem can close on the centreplane without crossing it.
"""

from __future__ import annotations

import numpy as np
import rhino3dm as rhino


DEGREE = 3
ORDER = DEGREE + 1


def _as_points(points: np.ndarray) -> np.ndarray:
    array = np.asarray(points, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] != 3:
        raise ValueError("points must have shape (n, 3)")
    if len(array) < DEGREE + 1:
        raise ValueError(f"need at least {DEGREE + 1} points for a cubic interpolant")
    if not np.all(np.isfinite(array)):
        raise ValueError("interpolation points must be finite")
    return array


def chord_length_parameters(points: np.ndarray) -> np.ndarray:
    pts = _as_points(points)
    lengths = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    total = float(lengths.sum())
    params = np.zeros(len(pts), dtype=np.float64)
    if total <= 0.0:
        params[:] = np.linspace(0.0, 1.0, len(pts))
        return params
    params[1:] = np.cumsum(lengths) / total
    params[-1] = 1.0
    for i in range(1, len(params)):
        if params[i] <= params[i - 1]:
            params[i] = min(1.0, params[i - 1] + 1e-12)
    params[-1] = 1.0
    return params


def averaged_parameters(parameter_rows: list[np.ndarray]) -> np.ndarray:
    stacked = np.vstack(parameter_rows)
    mean = stacked.mean(axis=0)
    mean[0] = 0.0
    mean[-1] = 1.0
    for i in range(1, len(mean)):
        if mean[i] <= mean[i - 1]:
            mean[i] = min(1.0, mean[i - 1] + 1e-12)
    mean[-1] = 1.0
    return mean


def averaged_knots(params: np.ndarray, degree: int = DEGREE) -> np.ndarray:
    """Clamped knot vector for global interpolation, length n + degree + 2."""
    u = np.asarray(params, dtype=np.float64)
    n = len(u) - 1
    knots = np.zeros(n + degree + 2, dtype=np.float64)
    knots[-(degree + 1) :] = 1.0
    for j in range(1, n - degree + 1):
        knots[j + degree] = float(np.mean(u[j : j + degree]))
    return knots


def find_span(n: int, degree: int, u: float, knots: np.ndarray) -> int:
    if u >= knots[n + 1]:
        return n
    if u <= knots[degree]:
        return degree
    low, high = degree, n + 1
    mid = (low + high) // 2
    while u < knots[mid] or u >= knots[mid + 1]:
        if u < knots[mid]:
            high = mid
        else:
            low = mid
        mid = (low + high) // 2
    return mid


def basis_functions(span: int, u: float, degree: int, knots: np.ndarray) -> np.ndarray:
    values = np.zeros(degree + 1, dtype=np.float64)
    left = np.zeros(degree + 1, dtype=np.float64)
    right = np.zeros(degree + 1, dtype=np.float64)
    values[0] = 1.0
    for j in range(1, degree + 1):
        left[j] = u - knots[span + 1 - j]
        right[j] = knots[span + j] - u
        saved = 0.0
        for r in range(j):
            denom = right[r + 1] + left[j - r]
            temp = 0.0 if denom == 0.0 else values[r] / denom
            values[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        values[j] = saved
    return values


def interpolate_curve(points: np.ndarray, params: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Return cubic control points and a clamped knot vector interpolating ``points``."""
    samples = _as_points(points)
    u = chord_length_parameters(samples) if params is None else np.asarray(params, dtype=np.float64)
    if len(u) != len(samples):
        raise ValueError("parameter count must match point count")
    knots = averaged_knots(u)
    n = len(samples) - 1
    matrix = np.zeros((n + 1, n + 1), dtype=np.float64)
    for i in range(n + 1):
        span = find_span(n, DEGREE, float(u[i]), knots)
        basis = basis_functions(span, float(u[i]), DEGREE, knots)
        matrix[i, span - DEGREE : span + 1] = basis
    control = np.linalg.solve(matrix, samples)
    return control, knots


def _surface_parameters(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    nu, nv, _ = samples.shape
    u_rows = [chord_length_parameters(samples[:, j, :]) for j in range(nv)]
    v_rows = [chord_length_parameters(samples[i, :, :]) for i in range(nu)]
    return averaged_parameters(u_rows), averaged_parameters(v_rows)


def interpolate_surface(grid: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Interpolate a (nu, nv, 3) sample grid with a bicubic NURBS surface.

    Returns control points, U knots, V knots, U parameters, and V parameters.
    """
    samples = np.asarray(grid, dtype=np.float64)
    if samples.ndim != 3 or samples.shape[2] != 3:
        raise ValueError("surface grid must have shape (nu, nv, 3)")
    nu, nv, _ = samples.shape
    if nu < ORDER or nv < ORDER:
        raise ValueError(f"surface grid must be at least {ORDER} x {ORDER}")

    u_params, v_params = _surface_parameters(samples)

    row_controls = np.zeros_like(samples)
    v_knots = averaged_knots(v_params)
    for i in range(nu):
        control, _ = interpolate_curve(samples[i], v_params)
        row_controls[i] = control

    controls = np.zeros_like(samples)
    u_knots = averaged_knots(u_params)
    for j in range(nv):
        control, _ = interpolate_curve(row_controls[:, j, :], u_params)
        controls[:, j, :] = control
    return controls, u_knots, v_knots, u_params, v_params


def pchip_slopes(parameters: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Fritsch-Carlson monotone cubic slopes for one scalar sample sequence."""
    u = np.asarray(parameters, dtype=np.float64)
    y = np.asarray(values, dtype=np.float64)
    if len(u) != len(y):
        raise ValueError("PCHIP parameter count must match value count")
    n = len(u) - 1
    if n < 1:
        raise ValueError("PCHIP needs at least two samples")
    h = np.diff(u)
    if np.any(h <= 0.0):
        raise ValueError("PCHIP parameters must be strictly increasing")
    delta = np.diff(y) / h
    slopes = np.zeros(n + 1, dtype=np.float64)
    if n == 1:
        slopes[:] = delta[0]
        return slopes
    for i in range(1, n):
        if delta[i - 1] == 0.0 or delta[i] == 0.0 or np.sign(delta[i - 1]) != np.sign(delta[i]):
            slopes[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            slopes[i] = (w1 + w2) / (w1 / delta[i - 1] + w2 / delta[i])

    def _edge(h0: float, h1: float, m0: float, m1: float) -> float:
        slope = ((2.0 * h0 + h1) * m0 - h0 * m1) / (h0 + h1)
        if np.sign(slope) != np.sign(m0):
            return 0.0
        if np.sign(m0) != np.sign(m1) and abs(slope) > 3.0 * abs(m0):
            return 3.0 * m0
        return float(slope)

    slopes[0] = _edge(float(h[0]), float(h[1]), float(delta[0]), float(delta[1]))
    slopes[-1] = _edge(float(h[-1]), float(h[-2]), float(delta[-1]), float(delta[-2]))
    return slopes


def monotone_bezier_chain(points: np.ndarray, parameters: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Convert a Fritsch-Carlson interpolant into a cubic Bezier-chain B-spline."""
    samples = _as_points(points)
    u = np.asarray(parameters, dtype=np.float64)
    if len(u) != len(samples):
        raise ValueError("parameter count must match point count")
    slopes = np.zeros_like(samples)
    for dim in range(3):
        slopes[:, dim] = pchip_slopes(u, samples[:, dim])
    controls = [samples[0]]
    knots = [float(u[0])] * ORDER
    last = len(samples) - 1
    for i in range(last):
        span = float(u[i + 1] - u[i])
        controls.append(samples[i] + (span / 3.0) * slopes[i])
        controls.append(samples[i + 1] - (span / 3.0) * slopes[i + 1])
        controls.append(samples[i + 1])
        if i < last - 1:
            knots.extend([float(u[i + 1])] * DEGREE)
    knots.extend([float(u[-1])] * ORDER)
    return np.asarray(controls, dtype=np.float64), np.asarray(knots, dtype=np.float64)


def _bezier_chain_with_slopes(
    points: np.ndarray,
    parameters: np.ndarray,
    slopes: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Cubic Bezier chain that interpolates points with the given dP/du."""
    samples = _as_points(points)
    u = np.asarray(parameters, dtype=np.float64)
    deriv = np.asarray(slopes, dtype=np.float64)
    controls = [samples[0]]
    knots = [float(u[0])] * ORDER
    last = len(samples) - 1
    for i in range(last):
        span = float(u[i + 1] - u[i])
        controls.append(samples[i] + (span / 3.0) * deriv[i])
        controls.append(samples[i + 1] - (span / 3.0) * deriv[i + 1])
        controls.append(samples[i + 1])
        if i < last - 1:
            knots.extend([float(u[i + 1])] * DEGREE)
    knots.extend([float(u[-1])] * ORDER)
    return np.asarray(controls, dtype=np.float64), np.asarray(knots, dtype=np.float64)


def interpolate_surface_monotone_u(
    grid: np.ndarray,
    centreline_slopes: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Interpolate a station grid with C2 sections and monotone longitudinal Y.

    Each station is still a C2 cubic interpolant. Longitudinal curves use
    Fritsch-Carlson slopes so a bow that closes on ``y = 0`` cannot overshoot
    across the centreplane, and the surface still interpolates every station.
    """
    samples = np.asarray(grid, dtype=np.float64)
    if samples.ndim != 3 or samples.shape[2] != 3:
        raise ValueError("surface grid must have shape (nu, nv, 3)")
    nu, nv, _ = samples.shape
    if nu < ORDER or nv < ORDER:
        raise ValueError(f"surface grid must be at least {ORDER} x {ORDER}")

    u_params, v_params = _surface_parameters(samples)
    row_controls = np.zeros_like(samples)
    v_knots = averaged_knots(v_params)
    for i in range(nu):
        control, _ = interpolate_curve(samples[i], v_params)
        row_controls[i] = control

    columns = []
    u_knots = None
    for j in range(nv):
        if j == 0 and centreline_slopes is not None:
            control, knots = _bezier_chain_with_slopes(
                row_controls[:, j, :], u_params, centreline_slopes
            )
        else:
            control, knots = monotone_bezier_chain(row_controls[:, j, :], u_params)
        columns.append(control)
        u_knots = knots
    if u_knots is None:
        raise RuntimeError("monotone surface interpolation produced no U knots")
    controls = np.stack(columns, axis=1)
    return controls, u_knots, v_knots, u_params, v_params


def _nurbs_surface_from_controls(
    controls: np.ndarray,
    u_knots: np.ndarray,
    v_knots: np.ndarray,
) -> rhino.NurbsSurface:
    nu, nv, _ = controls.shape
    surface = rhino.NurbsSurface.Create(3, False, ORDER, ORDER, nu, nv)
    if surface is None:
        raise RuntimeError("rhino3dm failed to allocate a NurbsSurface")
    # rhino3dm stores the knot vector without the duplicated first and last knots.
    if surface.KnotsU.Count != len(u_knots) - 2 or surface.KnotsV.Count != len(v_knots) - 2:
        raise RuntimeError(
            "unexpected rhino3dm knot counts: "
            f"U {surface.KnotsU.Count} V {surface.KnotsV.Count} for {nu}x{nv} control points"
        )
    for i in range(surface.KnotsU.Count):
        surface.KnotsU[i] = float(u_knots[i + 1])
    for i in range(surface.KnotsV.Count):
        surface.KnotsV[i] = float(v_knots[i + 1])
    for i in range(nu):
        for j in range(nv):
            point = controls[i, j]
            surface.Points.SetPoint(i, j, rhino.Point3d(float(point[0]), float(point[1]), float(point[2])))
    if not surface.IsValid:
        log = surface.IsValidWithLog()
        raise RuntimeError(f"generated NURBS surface is invalid: {log}")
    return surface


def nurbs_surface_from_grid(grid: np.ndarray) -> rhino.NurbsSurface:
    """Build a valid non-rational bicubic interpolating ``NurbsSurface``."""
    controls, u_knots, v_knots, _, _ = interpolate_surface(grid)
    return _nurbs_surface_from_controls(controls, u_knots, v_knots)


def nurbs_surface_from_grid_monotone_u(
    grid: np.ndarray,
    centreline_slopes: np.ndarray | None = None,
) -> rhino.NurbsSurface:
    """Build a station-interpolating hull surface that preserves the Y half-space."""
    controls, u_knots, v_knots, _, _ = interpolate_surface_monotone_u(grid, centreline_slopes)
    return _nurbs_surface_from_controls(controls, u_knots, v_knots)


def control_net_from_surface(surface: rhino.NurbsSurface) -> np.ndarray:
    """Return the Euclidean control net with shape ``(nu, nv, 3)``."""
    nu = int(surface.Points.CountU)
    nv = int(surface.Points.CountV)
    controls = np.zeros((nu, nv, 3), dtype=np.float64)
    for i in range(nu):
        for j in range(nv):
            ok, point = surface.Points.GetPoint(i, j)
            if not ok:
                raise RuntimeError(f"failed to read NURBS control point ({i}, {j})")
            controls[i, j] = (float(point.X), float(point.Y), float(point.Z))
    if not np.all(np.isfinite(controls)):
        raise RuntimeError("NURBS control net contains non-finite coordinates")
    return controls


def _full_knots_from_surface(surface: rhino.NurbsSurface, direction: int) -> np.ndarray:
    knots = surface.KnotsU if direction == 0 else surface.KnotsV
    domain = surface.Domain(direction)
    values = [float(domain.T0)]
    values.extend(float(knots[i]) for i in range(knots.Count))
    values.append(float(domain.T1))
    return np.asarray(values, dtype=np.float64)


def surface_from_control_net(
    template: rhino.NurbsSurface,
    controls: np.ndarray,
) -> rhino.NurbsSurface:
    """Rebuild a non-rational bicubic surface from ``template`` knots and a new net."""
    net = np.asarray(controls, dtype=np.float64)
    if net.ndim != 3 or net.shape[2] != 3:
        raise ValueError("control net must have shape (nu, nv, 3)")
    if net.shape[0] != int(template.Points.CountU) or net.shape[1] != int(template.Points.CountV):
        raise ValueError(
            "control net shape "
            f"{net.shape[:2]} does not match surface {(template.Points.CountU, template.Points.CountV)}"
        )
    if not np.all(np.isfinite(net)):
        raise ValueError("control net coordinates must be finite")
    return _nurbs_surface_from_controls(
        net,
        _full_knots_from_surface(template, 0),
        _full_knots_from_surface(template, 1),
    )


def evaluate_surface(surface: rhino.NurbsSurface, u: float, v: float) -> np.ndarray:
    domain_u = surface.Domain(0)
    domain_v = surface.Domain(1)
    uu = domain_u.T0 + float(u) * (domain_u.T1 - domain_u.T0)
    vv = domain_v.T0 + float(v) * (domain_v.T1 - domain_v.T0)
    point = surface.PointAt(uu, vv)
    xyz = np.array([point.X, point.Y, point.Z], dtype=np.float64)
    if not np.all(np.isfinite(xyz)):
        raise RuntimeError(f"NURBS evaluation returned non-finite coordinates at ({u}, {v})")
    return xyz


def sample_surface(surface: rhino.NurbsSurface, n_u: int, n_v: int) -> np.ndarray:
    if n_u < 2 or n_v < 2:
        raise ValueError("surface sampling requires at least 2 points in each direction")
    return sample_surface_at_params(
        surface,
        np.linspace(0.0, 1.0, n_u),
        np.linspace(0.0, 1.0, n_v),
    )


def sample_surface_at_params(
    surface: rhino.NurbsSurface,
    u_params: np.ndarray,
    v_params: np.ndarray,
) -> np.ndarray:
    u_params = np.asarray(u_params, dtype=np.float64)
    v_params = np.asarray(v_params, dtype=np.float64)
    if len(u_params) < 2 or len(v_params) < 2:
        raise ValueError("surface sampling requires at least 2 parameters in each direction")
    grid = np.zeros((len(u_params), len(v_params), 3), dtype=np.float64)
    for i, u in enumerate(u_params):
        for j, v in enumerate(v_params):
            grid[i, j] = evaluate_surface(surface, float(u), float(v))
    return grid


def surface_bounding_box(surface: rhino.NurbsSurface) -> tuple[np.ndarray, np.ndarray]:
    box = surface.GetBoundingBox()
    lo = np.array([box.Min.X, box.Min.Y, box.Min.Z], dtype=np.float64)
    hi = np.array([box.Max.X, box.Max.Y, box.Max.Z], dtype=np.float64)
    return lo, hi
